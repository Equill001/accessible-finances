"""Deterministic USD paper wallets. Market adapters cannot execute transactions."""
import csv
import hashlib
import json
import math
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_UP
from pathlib import Path

D = Decimal
CENT = D("0.01")
BTC_UNIT = D("0.00000001")
BOTH = ("spot", "prediction")
COHORTS = {
    "crypto": (("spot",), ("spot",)),
    "prediction": (("prediction",), ("prediction",)),
    "crypto-informed": (BOTH, ("spot",)),
    "prediction-informed": (BOTH, ("prediction",)),
    "hybrid": (BOTH, BOTH),
    "cash": ((), ()),
    "passive": (("spot",), ("spot",)),
}
STRATEGIES = ("momentum", "fairvalue", "random", "cash", "passive", "custom")
SOURCES = ("fixture", "live", "replay")
RECORDED = ("live", "replay")  # real observations, subject to freshness limits
MAX_QUOTE_AGE = 120  # seconds
ENGINE_VERSION = "paper-v2"  # v2: Kalshi's published taker fee formula for prediction contracts
HISTORY_LIMIT = 240
HISTORY_SECONDS = 6 * 3600
MIN_RETURNS = 10
FAIR_MARGIN = 0.02     # extra edge required beyond fees before acting on the fair-value estimate
MIN_BUY_SECONDS = 900  # no new contract purchases in the last 15 minutes before close
RANDOM_RATE = 0.15     # chance per observation that the no-skill control trades
# Planned groups for a fair-value comparison: three cross-market agents, two no-skill controls
# that pay the same costs, and the two benchmarks.
FAIR_PLAN = (
    ("Fair value: prediction trades", "prediction-informed", "fairvalue"),
    ("Fair value: Bitcoin trades", "crypto-informed", "fairvalue"),
    ("Fair value: both markets", "hybrid", "fairvalue"),
    ("Random prediction trades (no-skill control)", "prediction", "random"),
    ("Random Bitcoin trades (no-skill control)", "crypto", "random"),
    ("Holding cash (benchmark)", "cash", "cash"),
    ("Holding Bitcoin (benchmark)", "passive", "passive"),
)


def number(value):
    try:
        result = D(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Expected a decimal number.") from None
    if not result.is_finite() or abs(result) > D("1e15") or result.as_tuple().exponent < -18:
        raise ValueError("Number outside the supported precision or range.")
    return result


def plain(value):
    """Lossless, JSON-safe decimal text."""
    raw = format(value, "f")
    return (raw.rstrip("0").rstrip(".") if "." in raw else raw) if value else "0"


def instant(text):
    if not isinstance(text, str):
        raise ValueError("Time must be an ISO 8601 date with a UTC offset.")
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.utcoffset() is None:
        raise ValueError("Time requires a UTC offset.")
    return dt.astimezone(timezone.utc)


def time_key(text):
    return instant(text).isoformat(timespec="microseconds")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def validate(frame):
    try:
        if frame["source"] not in SOURCES:
            raise ValueError("Unknown observation source.")
        when = instant(frame["timestamp"])
        for market in BOTH:
            q = frame[market]
            bid, ask, bid_size, ask_size = (number(q[k]) for k in ("bid", "ask", "bid_size", "ask_size"))
            if not (0 < bid <= ask and bid_size > 0 and ask_size > 0):
                raise ValueError("Invalid executable quote or displayed depth.")
            if not isinstance(q["symbol"], str) or not q["symbol"]:
                raise ValueError("Quote requires an instrument.")
            seen = instant(q["observed_at"])
            if seen > when:
                raise ValueError("A quote cannot arrive from the future.")
            if frame["source"] in RECORDED and (when - seen).total_seconds() > MAX_QUOTE_AGE:
                raise ValueError("Stale quote. Observations older than two minutes are not used.")
        if frame["spot"]["symbol"] != "BTC-USD":
            raise ValueError("Unsupported spot instrument.")
        event = frame["prediction"]
        if "strike" in event and number(event["strike"]) <= 0:
            raise ValueError("A contract strike must be a positive price.")
        if number(event["ask"]) > 1 or instant(event["closes_at"]) <= when:
            raise ValueError("YES quotes must belong to an open contract and be at most one dollar.")
        settlements = frame.get("settlements", [])
        if not isinstance(settlements, list) or len(settlements) > 64:
            raise ValueError("Settlements must be a short list.")
        for item in settlements:
            if (not isinstance(item.get("symbol"), str) or not item["symbol"]
                    or item["symbol"] == event["symbol"] or item.get("result") not in ("yes", "no")
                    or instant(item["settled_at"]) > when):
                raise ValueError("Each settlement needs a closed contract, a yes or no result and a past time.")
    except (KeyError, TypeError):
        raise ValueError("Incomplete market frame.") from None


def strike_of(quote):
    """Strike of an "above the strike" YES contract, from the frame or its ticker (…-T48749.99)."""
    if quote.get("strike") is not None:
        return str(quote["strike"])
    found = re.search(r"-T(\d+(?:\.\d+)?)$", quote["symbol"])
    return found.group(1) if found else None


def volatility(history):
    """Per-square-root-second volatility from timestamped mids; None if history is too short."""
    returns = []
    for (t0, p0), (t1, p1) in zip(history, history[1:]):
        dt = (instant(t1) - instant(t0)).total_seconds()
        if dt > 0 and float(p0) > 0 and float(p1) > 0:
            returns.append(math.log(float(p1) / float(p0)) ** 2 / dt)
    if len(returns) < MIN_RETURNS:
        return None
    variance = sum(returns) / len(returns)
    return math.sqrt(variance) if variance > 0 else None


def fair_probability(spot, strike, sigma, seconds):
    """Chance the price ends above the strike, assuming no drift (a deliberately simple model)."""
    if seconds <= 0 or sigma <= 0 or spot <= 0 or strike <= 0:
        return None
    spread = sigma * math.sqrt(seconds)
    d2 = (math.log(spot / strike) - spread * spread / 2) / spread
    return 0.5 * (1 + math.erf(d2 / math.sqrt(2)))


def kalshi_fee_per_contract(price):
    return 0.07 * price * (1 - price)


def cash_rule(current, previous, executable, context=None):
    return {}


def passive_rule(current, previous, executable, context=None):
    return {"spot": "buy"}


def random_rule(current, previous, executable, context):
    """No-skill control: a reproducible coin flip per market per observation, same costs as everyone."""
    actions = {}
    for market in executable:
        if market not in current:
            continue
        digest = hashlib.sha256(f"{context['seed']}|{context['time']}|{market}".encode()).hexdigest()
        if int(digest[:8], 16) / 2 ** 32 < RANDOM_RATE:
            actions[market] = "sell" if current[market]["symbol"] in context["held"] else "buy"
    return actions


def fairvalue_rule(current, previous, executable, context):
    """Cross-market hypothesis: compare Kalshi's YES price with a volatility-based estimate.

    Prediction trades buy YES when the estimate exceeds the ask by more than the fee plus a
    margin, and sell when the bid exceeds the estimate by the same amount. Bitcoin trades read
    the gap the other way: a contract priced above the no-drift estimate is taken as the
    prediction market expecting a rise. Both are hypotheses under test, not known edges.
    """
    notes = context["notes"]
    spot, event = current.get("spot"), current.get("prediction")
    if not spot or not event or event.get("strike") is None:
        notes["reason"] = "Needs both markets and a contract with a known strike."
        return {}
    sigma = volatility(context["history"])
    if sigma is None:
        notes["reason"] = "Not enough Bitcoin price history yet to estimate volatility."
        return {}
    seconds = (instant(event["closes_at"]) - instant(context["time"])).total_seconds()
    fair = fair_probability(float(spot["mid"]), float(event["strike"]), sigma, seconds)
    if fair is None:
        notes["reason"] = "Could not estimate a fair chance for this contract."
        return {}
    bid, ask = float(event["bid"]), float(event["ask"])
    notes.update(fair=round(fair, 4), bid=bid, ask=ask, minutes_left=round(seconds / 60, 1),
                 volatility_per_hour=round(sigma * 60, 6))
    actions = {}
    if "prediction" in executable:
        held = event["symbol"] in context["held"]
        if not held and seconds >= MIN_BUY_SECONDS and fair - ask > kalshi_fee_per_contract(ask) + FAIR_MARGIN:
            actions["prediction"] = "buy"
        elif held and bid - fair > kalshi_fee_per_contract(bid) + FAIR_MARGIN:
            actions["prediction"] = "sell"
    if "spot" in executable:
        gap = (bid + ask) / 2 - fair
        if gap > FAIR_MARGIN + 0.01:
            actions["spot"] = "buy"
        elif gap < -(FAIR_MARGIN + 0.01):
            actions["spot"] = "sell"
    return actions


def momentum_rule(current, previous, executable, context=None):
    """One vote per observable market; a missing comparable observation means wait."""
    if not current or current.keys() != previous.keys():
        return {}
    score = 0
    for market, quote in current.items():
        prior = previous[market]
        if prior["symbol"] != quote["symbol"]:
            return {}
        move = D(quote["mid"]) - D(prior["mid"])
        score += (move > 0) - (move < 0)
    if score == 0:
        return {}
    return {market: "buy" if score > 0 else "sell" for market in executable}


# A strategy described in words is stored as data from this fixed vocabulary, never as code.
# Buy conditions must all hold; any one sell condition sells. No sell conditions: hold to settlement.
RULE_KINDS = {
    "buy": ("price_below", "price_above", "edge_above", "minutes_left_above", "minutes_left_below",
            "btc_up_pct", "btc_down_pct"),
    "sell": ("profit_cents", "loss_cents", "price_above", "minutes_left_below", "profit_pct", "loss_pct"),
}
RULE_LIMITS = {"price_below": (1, 99), "price_above": (1, 99), "edge_above": (0, 50),
               "minutes_left_above": (0, 1440), "minutes_left_below": (1, 1440),
               "btc_up_pct": (0.01, 50), "btc_down_pct": (0.01, 50), "profit_cents": (1, 99),
               "loss_cents": (1, 99), "profit_pct": (0.1, 100), "loss_pct": (0.1, 100)}
CONTRACT_KINDS = {"price_below", "price_above", "edge_above", "minutes_left_above", "minutes_left_below",
                  "profit_cents", "loss_cents"}
BITCOIN_KINDS = {"profit_pct", "loss_pct"}
NEEDS_BITCOIN_PRICES = {"edge_above", "btc_up_pct", "btc_down_pct"}
MOVE_WINDOW = 3600  # "in the last hour"


def check_rules(spec):
    """Validate a strategy described in words. Returns the group it needs; plain-language errors."""
    if not isinstance(spec, dict) or spec.get("market") not in ("prediction", "spot"):
        raise ValueError("A strategy must trade either Kalshi contracts or Bitcoin.")
    market, buy, sell = spec["market"], spec.get("buy"), spec.get("sell", [])
    if not isinstance(buy, list) or not 1 <= len(buy) <= 4 or not isinstance(sell, list) or len(sell) > 4:
        raise ValueError("A strategy needs one to four conditions for buying and at most four for selling.")
    for side, items in (("buy", buy), ("sell", sell)):
        for item in items:
            if not isinstance(item, dict) or item.get("kind") not in RULE_KINDS[side]:
                raise ValueError(f"One of the {side}ing conditions is not one the lab understands.")
            kind = item["kind"]
            if market == "spot" and kind in CONTRACT_KINDS:
                raise ValueError("Contract prices and minutes left only apply to Kalshi contracts. For Bitcoin, "
                                 "use Bitcoin moves, and profit or loss in percent.")
            if market == "prediction" and kind in BITCOIN_KINDS:
                raise ValueError("For Kalshi contracts, give profit or loss in cents per contract, not percent.")
            low, high = RULE_LIMITS[kind]
            try:
                value = float(item["value"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("Every condition needs a number.") from None
            if not low <= value <= high:
                raise ValueError(f"A number in one condition is out of range. It must be from {low:g} to {high:g}.")
    if market == "spot":
        return "crypto"
    return "prediction-informed" if any(i["kind"] in NEEDS_BITCOIN_PRICES for i in buy + sell) else "prediction"


def custom_rule(current, previous, executable, context):
    """Apply a checked rule set from check_rules. Buy prices use the ask, sell prices the bid."""
    spec, notes = context["rules"], context["notes"]
    market = spec["market"]
    quote = current.get(market)
    if not quote or market not in executable:
        notes["reason"] = "Waiting for this market's prices."
        return {}
    bid, ask = float(quote["bid"]), float(quote["ask"])
    now_s = instant(context["time"]).timestamp()
    minutes = None
    if market == "prediction":
        minutes = (instant(quote["closes_at"]).timestamp() - now_s) / 60
    spot, move, fair = current.get("spot"), None, None
    if spot and context["history"]:
        past = next((h for h in context["history"] if instant(h[0]).timestamp() >= now_s - MOVE_WINDOW), None)
        if past and instant(past[0]).timestamp() <= now_s - MOVE_WINDOW / 2:  # at least half an hour of history
            move = 100 * (float(spot["mid"]) / float(past[1]) - 1)
    if spot and market == "prediction" and quote.get("strike") is not None:
        sigma = volatility(context["history"])
        if sigma is not None:
            fair = fair_probability(float(spot["mid"]), float(quote["strike"]), sigma, minutes * 60)
    position = context["positions"].get(quote["symbol"])
    cost = float(position["basis"]) / float(position["quantity"]) if position else None

    def holds(item, price):
        kind, value = item["kind"], float(item["value"])
        checks = {
            "price_below": lambda: price < value / 100, "price_above": lambda: price > value / 100,
            "edge_above": lambda: fair is not None and fair - ask > value / 100,
            "minutes_left_above": lambda: minutes is not None and minutes > value,
            "minutes_left_below": lambda: minutes is not None and minutes < value,
            "btc_up_pct": lambda: move is not None and move > value,
            "btc_down_pct": lambda: move is not None and move < -value,
            "profit_cents": lambda: cost is not None and (bid - cost) * 100 >= value,
            "loss_cents": lambda: cost is not None and (cost - bid) * 100 >= value,
            "profit_pct": lambda: cost is not None and 100 * (bid / cost - 1) >= value,
            "loss_pct": lambda: cost is not None and 100 * (1 - bid / cost) >= value,
        }
        return checks[kind]()

    notes.update(bid=bid, ask=ask)
    if minutes is not None:
        notes["minutes_left"] = round(minutes, 1)
    if move is not None:
        notes["bitcoin_move_pct_last_hour"] = round(move, 3)
    if fair is not None:
        notes["fair"] = round(fair, 4)
    if quote["symbol"] not in context["held"]:
        return {market: "buy"} if all(holds(c, ask) for c in spec["buy"]) else {}
    return {market: "sell"} if any(holds(c, bid) for c in spec["sell"]) else {}


# Strategy functions receive only projected observations and permitted market names.
RULES = {"momentum": momentum_rule, "fairvalue": fairvalue_rule, "random": random_rule,
         "cash": cash_rule, "passive": passive_rule, "custom": custom_rule}


def wallet(capital):
    return {
        "cash": plain(capital), "positions": {}, "pending": {}, "previous": {},
        "first_frame": None, "last_frame": None, "frames": 0, "fills": 0,
        "fees": "0", "spread_cost": "0", "slippage_cost": "0", "operating_cost": "0",
        "realized": "0", "peak": plain(capital), "drawdown_pct": "0",
        "first_target_frame": None, "history": [],
    }


def balance(w, initial):
    values = sum((D(p["value"]) for p in w["positions"].values()), D(0))
    basis = sum((D(p["basis"]) for p in w["positions"].values()), D(0))
    equity = D(w["cash"]) + values - D(w["operating_cost"])
    pnl = equity - initial
    return {
        "cash": w["cash"], "equity": plain(equity), "pnl": plain(pnl),
        "return_pct": plain(100 * pnl / initial), "unrealized": plain(values - basis),
        "realized": w["realized"], "fees": w["fees"], "spread_cost": w["spread_cost"],
        "slippage_cost": w["slippage_cost"], "operating_cost": w["operating_cost"],
        "drawdown_pct": w["drawdown_pct"], "fills": w["fills"], "frames": w["frames"],
        "first_frame": w["first_frame"], "last_frame": w["last_frame"],
        "first_target_frame": w["first_target_frame"],
        "positions": list(w["positions"].values()),
    }


def settle(w, frame):
    """Apply published contract results to held YES positions. Returns ledger entries.

    A YES contract pays one dollar if the result is yes and nothing if no. Settlement
    is not a trade, so no trading fee, spread or slippage applies.
    """
    entries = []
    for item in frame.get("settlements", []):
        pos = w["positions"].get(item["symbol"])
        if not pos or pos["market"] != "prediction":
            continue
        quantity, basis = D(pos["quantity"]), D(pos["basis"])
        payout = quantity if item["result"] == "yes" else D(0)
        w["cash"] = plain(D(w["cash"]) + payout)
        w["realized"] = plain(D(w["realized"]) + payout - basis)
        del w["positions"][item["symbol"]]
        entries.append((f"Contract {item['symbol']} settled {item['result'].upper()}. "
                        f"Paid ${payout:.2f} for {plain(quantity)} contracts.",
                        {**item, "quantity": plain(quantity), "payout": plain(payout),
                         "basis": plain(basis), "realized": plain(payout - basis)}))
    return entries


def mark(w, frame):
    for pos in w["positions"].values():
        quote = frame[pos["market"]]
        pos["stale"] = pos["symbol"] != quote["symbol"]
        pos["bid"] = "0" if pos["stale"] else str(quote["bid"])
        pos["value"] = plain(D(pos["quantity"]) * D(pos["bid"]))


def fee(price, quantity, market, engine=ENGINE_VERSION):
    """Trading fee, rounded up to a cent. Old agents keep the fee model they were created with.

    Spot: 0.6% of notional (Coinbase's entry-tier taker rate). Prediction, paper-v2: Kalshi's
    published general taker formula, 0.07 x contracts x price x (1 - price). paper-v1 used a
    flat 2% of notional, which undercharged near even odds.
    """
    if market == "spot":
        raw = price * quantity * D("0.006")
    elif engine == "paper-v1":
        raw = price * quantity * D("0.02")
    else:
        raw = D("0.07") * quantity * price * (1 - price)
    return raw.quantize(CENT, rounding=ROUND_UP)


def attempt_fill(w, cfg, frame, market, intent, markets):
    """The broker independently checks permissions, capacity, units, and available dollars."""
    if market not in markets or intent["side"] not in ("buy", "sell"):
        return "rejection", "Order outside this agent's permissions.", {}
    q = frame[market]
    if intent["symbol"] != q["symbol"]:
        return "rejection", "Contract changed before execution.", {}
    if frame["source"] in RECORDED and (instant(frame["timestamp"]) - instant(intent["at"])).total_seconds() > 120:
        return "rejection", "Live signal expired before the next quote.", {}
    buy = intent["side"] == "buy"
    touch = D(q["ask"] if buy else q["bid"])
    depth = D(q["ask_size"] if buy else q["bid_size"])
    slip = touch * D("0.0005") if market == "spot" else D("0.001")
    price = touch + slip if buy else max(D(0), touch - slip)
    if market == "prediction":
        price = min(D(1), price)
    unit = BTC_UNIT if market == "spot" else D(1)
    pos = w["positions"].get(q["symbol"])
    if not price:
        return "rejection", "Modeled exit yields no proceeds.", {}
    if buy:
        if pos:
            return "rejection", "Position already held.", {}
        # Equal budget per executable market. Previously committed cost basis includes
        # outstanding, unquoted contracts and cannot be redeployed on a ticker rollover.
        used = sum((D(p["basis"]) for p in w["positions"].values() if p["market"] == market), D(0))
        allocation = D(cfg["initial"]) * D(cfg["exposure_pct"]) / 100 / len(markets)
        budget = min(D(w["cash"]), allocation - used)
        engine = cfg.get("engine", "paper-v1")
        # Search lot counts because the venue-style fee rounds up to a cent.
        high = int(max(D(0), min(depth, budget / price)) / unit)
        low = 0
        while low < high:
            lots = (low + high + 1) // 2
            size = lots * unit
            if size * price + fee(price, size, market, engine) <= budget:
                low = lots
            else:
                high = lots - 1
        quantity = low * unit
    else:
        if pos is None:
            return "rejection", "No authorized position to sell.", {}
        quantity = min(depth, D(pos["quantity"])).quantize(unit, rounding=ROUND_DOWN)
    gross = quantity * price
    charge = fee(price, quantity, market, cfg.get("engine", "paper-v1"))
    if quantity <= 0 or (market == "spot" and gross < 1):
        return "rejection", "Budget or liquidity below the minimum order.", {}
    if not buy and gross <= charge:
        return "rejection", "Modeled exit fee consumes the proceeds.", {}
    cash = D(w["cash"])
    if buy:
        w["cash"] = plain(cash - gross - charge)
        w["positions"][q["symbol"]] = {
            "symbol": q["symbol"], "market": market, "quantity": plain(quantity),
            "basis": plain(gross + charge), "bid": str(q["bid"]), "stale": False,
            "value": plain(D(q["bid"]) * quantity),
        }
    else:
        old_qty, old_basis = D(pos["quantity"]), D(pos["basis"])
        cost = old_basis if quantity == old_qty else old_basis * quantity / old_qty
        w["cash"] = plain(cash + gross - charge)
        w["realized"] = plain(D(w["realized"]) + gross - charge - cost)
        if quantity == old_qty:
            del w["positions"][q["symbol"]]
        else:
            pos.update(quantity=plain(old_qty - quantity), basis=plain(old_basis - cost))
    spread_cost = quantity * (D(q["ask"]) - D(q["bid"])) / 2
    slip_cost = quantity * abs(price - touch)
    for key, value in (("fees", charge), ("spread_cost", spread_cost), ("slippage_cost", slip_cost)):
        w[key] = plain(D(w[key]) + value)
    side = intent["side"]
    return "fill", f"Simulated {side} of {plain(quantity)} {q['symbol']}.", {
        "symbol": q["symbol"], "market": market, "side": side, "quantity": plain(quantity),
        "price": plain(price), "gross": plain(gross), "fee": plain(charge),
        "spread_cost": plain(spread_cost), "slippage_cost": plain(slip_cost),
        "signal_time": intent["at"], "quote_time": q["observed_at"],
    }


class Lab:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            with self._transaction():
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if version not in (0, 1):
                    raise ValueError("This database requires a different laboratory version.")
                self.db.execute("""CREATE TABLE IF NOT EXISTS agents (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, cohort TEXT NOT NULL,
                    strategy TEXT NOT NULL, source TEXT NOT NULL, status TEXT NOT NULL,
                    config TEXT NOT NULL, wallet TEXT NOT NULL, comparison TEXT NOT NULL)""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS frames (
                    source TEXT NOT NULL, key TEXT NOT NULL, frame TEXT NOT NULL,
                    PRIMARY KEY(source, key))""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS records (
                    id INTEGER PRIMARY KEY, agent_id INTEGER NOT NULL REFERENCES agents(id),
                    timestamp TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL, data TEXT NOT NULL)""")
                self.db.execute("CREATE INDEX IF NOT EXISTS agent_records ON records(agent_id,id)")
                self.db.execute("PRAGMA user_version = 1")
        except BaseException:
            self.db.close()
            raise

    @contextmanager
    def _transaction(self, write=True):
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def close(self):
        self.db.close()

    def _record(self, agent_id, timestamp, kind, detail, data):
        self.db.execute("INSERT INTO records(agent_id,timestamp,kind,detail,data) VALUES(?,?,?,?,?)",
                        (agent_id, timestamp, kind, detail, json.dumps(data, allow_nan=False)))

    def create(self, name, cohort, capital, strategy="momentum", source="fixture", *,
               exposure_pct=None, max_loss_pct=100, target=10, cost_per_frame=0):
        with self._transaction():
            return self._create(name, cohort, capital, strategy, source, "", "paused",
                                exposure_pct, max_loss_pct, target, cost_per_frame)

    def create_custom(self, spec, name, capital, source="fixture", *, exposure_pct=None, max_loss_pct=100):
        """A strategy described in words, with a coin-flip control and holding cash beside it."""
        cohort = check_rules(spec)
        control = "crypto" if spec["market"] == "spot" else "prediction"
        comparison = str(uuid.uuid4())
        rules = {k: spec[k] for k in ("market", "buy", "sell") if k in spec}
        rules["words"] = str(spec.get("words", ""))[:2000]
        with self._transaction():
            return [
                self._create(f"Your strategy: {name}"[:120], cohort, capital, "custom", source, comparison,
                             "running", exposure_pct, max_loss_pct, 10, 0, rules=rules),
                self._create("Random trades (no-skill control)", control, capital, "random", source, comparison,
                             "running", exposure_pct, max_loss_pct, 10, 0),
                self._create("Holding cash (benchmark)", "cash", capital, "cash", source, comparison,
                             "running", None, 100, 10, 0),
            ]

    def create_comparison(self, capital, source="fixture", strategy="momentum"):
        if strategy == "momentum":
            plan = [(cohort, cohort, "momentum") for cohort in COHORTS]
        elif strategy == "fairvalue":
            plan = FAIR_PLAN
        else:
            raise ValueError("Comparisons use the momentum or fairvalue strategy.")
        comparison = str(uuid.uuid4())
        with self._transaction():
            return [self._create(name, cohort, capital, rule, source, comparison, "running", None, 100, 10, 0)
                    for name, cohort, rule in plan]

    def _create(self, name, cohort, capital, strategy, source, comparison, status,
                exposure_pct, max_loss_pct, target, cost_per_frame, rules=None):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise ValueError("Agent name must contain 1 to 120 characters.")
        if cohort not in COHORTS or source not in SOURCES or strategy not in STRATEGIES:
            raise ValueError("Unknown cohort, strategy, or source.")
        if cohort in ("cash", "passive"):
            strategy = cohort
        if strategy == "passive" and "spot" not in COHORTS[cohort][1]:
            raise ValueError("Passive ownership requires permission for the spot market.")
        if strategy == "custom" and (rules is None or check_rules(rules) != cohort):
            raise ValueError("A strategy described in words must be created from its checked rules.")
        if strategy == "fairvalue" and COHORTS[cohort][0] != BOTH:
            raise ValueError("The fair-value strategy reads both markets. Choose a group informed by both.")
        capital, loss, target, cost = map(number, (capital, max_loss_pct, target, cost_per_frame))
        default_exposure = 100 if strategy == "passive" else 50
        exposure = number(default_exposure if exposure_pct is None else exposure_pct)
        if not (CENT <= capital <= D("1e12") and 0 < exposure <= 100 and 0 < loss <= 100):
            raise ValueError("Capital must be $0.01 to $1 trillion and limits must be above 0% and at most 100%.")
        if capital != capital.quantize(CENT) or target <= 0 or cost < 0:
            raise ValueError("Enter capital in whole cents, a positive target and a nonnegative operating cost.")
        config = dict(initial=plain(capital), exposure_pct=plain(exposure), max_loss_pct=plain(loss),
                      target=plain(target), cost_per_frame=plain(cost), engine=ENGINE_VERSION)
        if strategy == "custom":
            config["rules"] = rules
        cur = self.db.execute("""INSERT INTO agents(name,cohort,strategy,source,status,config,wallet,comparison)
            VALUES(?,?,?,?,?,?,?,?)""", (name.strip(), cohort, strategy, source, status,
                                         json.dumps(config), json.dumps(wallet(capital)), comparison))
        self._record(cur.lastrowid, now(), "lifecycle", f"Created {status} simulation.", config)
        return cur.lastrowid

    def set_status(self, agent_id, status):
        if status not in ("paused", "running", "terminated"):
            raise ValueError("Unknown agent status.")
        with self._transaction():
            row = self.db.execute("SELECT status,wallet FROM agents WHERE id=?", (agent_id,)).fetchone()
            if not row:
                raise ValueError("Unknown agent.")
            if row["status"] == status:
                return
            if row["status"] == "terminated":
                raise ValueError("A terminated agent cannot restart.")
            w = json.loads(row["wallet"])
            w.update(pending={}, previous={})
            self.db.execute("UPDATE agents SET status=?,wallet=? WHERE id=?", (status, json.dumps(w), agent_id))
            self._record(agent_id, now(), "lifecycle", f"Agent {status}. Pending signals cleared.", {})

    def pause_all(self):
        """Emergency stop: pause every running agent in every source and clear pending signals."""
        with self._transaction():
            rows = self.db.execute("SELECT id,wallet FROM agents WHERE status='running' ORDER BY id").fetchall()
            for row in rows:
                w = json.loads(row["wallet"])
                w.update(pending={}, previous={})
                self.db.execute("UPDATE agents SET status='paused',wallet=? WHERE id=?", (json.dumps(w), row["id"]))
                self._record(row["id"], now(), "lifecycle", "Paused by pause-all. Pending signals cleared.", {})
        return len(rows)

    def open_symbols(self, source, market="prediction"):
        """Instruments held by any agent of this source, for settlement lookups."""
        held = set()
        for row in self.db.execute("SELECT wallet FROM agents WHERE source=?", (source,)):
            held.update(p["symbol"] for p in json.loads(row["wallet"])["positions"].values()
                        if p["market"] == market)
        return sorted(held)

    def latest_frame(self, source):
        row = self.db.execute("SELECT frame FROM frames WHERE source=? ORDER BY key DESC LIMIT 1",
                              (source,)).fetchone()
        return json.loads(row[0]) if row else None

    def last_time(self, source):
        frame = self.latest_frame(source)
        return frame["timestamp"] if frame else None

    def step(self, frame):
        validate(frame)
        body = json.dumps(frame, sort_keys=True, allow_nan=False)
        key = time_key(frame["timestamp"])
        with self._transaction():
            row = self.db.execute("SELECT key,frame FROM frames WHERE source=? ORDER BY key DESC LIMIT 1",
                                  (frame["source"],)).fetchone()
            if row and key <= row["key"]:
                if key == row["key"] and body == row["frame"]:
                    return False
                raise ValueError("Conflicting or out-of-order frame. Existing records are retained.")
            self.db.execute("INSERT INTO frames(source,key,frame) VALUES(?,?,?)", (frame["source"], key, body))
            for agent in self.db.execute("SELECT * FROM agents WHERE source=? AND status='running' ORDER BY id",
                                         (frame["source"],)).fetchall():
                self._advance(agent, frame)
        return True

    def _advance(self, agent, frame):
        w, cfg = json.loads(agent["wallet"]), json.loads(agent["config"])
        readable, executable = COHORTS[agent["cohort"]]
        ts, agent_id = frame["timestamp"], agent["id"]
        w["first_frame"] = w["first_frame"] or ts
        w["last_frame"] = ts
        w["frames"] += 1
        w["operating_cost"] = plain(D(w["operating_cost"]) + D(cfg["cost_per_frame"]))
        initial = D(cfg["initial"])
        floor = initial * (1 - D(cfg["max_loss_pct"]) / 100)
        if "spot" in readable:
            mid = plain((D(frame["spot"]["bid"]) + D(frame["spot"]["ask"])) / 2)
            cutoff = instant(ts).timestamp() - HISTORY_SECONDS
            history = [h for h in w.get("history", []) if instant(h[0]).timestamp() >= cutoff]
            w["history"] = (history + [[ts, mid]])[-HISTORY_LIMIT:]
        else:
            w.setdefault("history", [])
        for detail, data in settle(w, frame):
            self._record(agent_id, ts, "settlement", detail, data)
        mark(w, frame)
        if D(balance(w, initial)["equity"]) > floor:
            for market, intent in w["pending"].items():
                kind, detail, data = attempt_fill(w, cfg, frame, market, intent, executable)
                if kind == "fill":
                    w["fills"] += 1
                self._record(agent_id, ts, kind, detail, {"intent": intent, **data})
                mark(w, frame)
                if D(balance(w, initial)["equity"]) <= floor:
                    break
        w["pending"] = {}
        metrics = balance(w, initial)
        equity = D(metrics["equity"])
        peak = max(D(w["peak"]), equity)
        w["peak"] = plain(peak)
        w["drawdown_pct"] = plain(max(D(w["drawdown_pct"]), 100 * (peak - equity) / peak))
        if not w["first_target_frame"] and equity - initial >= D(cfg["target"]):
            w["first_target_frame"] = ts
        status = "running"
        if equity <= floor:
            status = "paused"
            w["previous"] = {}
            self._record(agent_id, ts, "lifecycle", "Loss threshold reached. Agent paused with holdings retained.", {})
        else:
            current = {}
            for m in readable:
                q = frame[m]
                current[m] = {"mid": plain((D(q["bid"]) + D(q["ask"])) / 2), "symbol": q["symbol"],
                              "bid": str(q["bid"]), "ask": str(q["ask"])}
                if m == "prediction":
                    current[m].update(closes_at=q["closes_at"], strike=strike_of(q))
            notes = {}
            context = {"history": w["history"], "time": ts, "seed": agent_id, "notes": notes,
                       "held": set(w["positions"]), "positions": w["positions"], "rules": cfg.get("rules")}
            actions = RULES[agent["strategy"]](current, w["previous"], executable, context)
            for market, side in actions.items():
                if market not in executable or side not in ("buy", "sell"):
                    raise ValueError("Strategy requested an unauthorized action.")
                symbol = current[market]["symbol"]
                if (side == "buy") == (symbol not in w["positions"]):
                    w["pending"][market] = {"side": side, "symbol": symbol, "at": ts}
            w["previous"] = current
            detail = "Queued for the next observation." if w["pending"] else "Hold."
            self._record(agent_id, ts, "decision", detail,
                         {"visible": current, "orders": w["pending"], "notes": notes})
        self._record(agent_id, ts, "valuation", "Paper portfolio marked at bid.", balance(w, initial))
        self.db.execute("UPDATE agents SET status=?,wallet=? WHERE id=?", (status, json.dumps(w), agent_id))

    def agents(self):
        results = []
        for row in self.db.execute("SELECT * FROM agents ORDER BY id"):
            agent = dict(row)
            cfg = json.loads(agent.pop("config"))
            w = json.loads(agent.pop("wallet"))
            results.append({**agent, **cfg, **balance(w, D(cfg["initial"]))})
        return results

    def _record_rows(self, agent_id=None, limit=None):
        sql = "SELECT * FROM records"
        args = []
        if agent_id is not None:
            sql += " WHERE agent_id=?"
            args.append(agent_id)
        if limit is not None:
            if not isinstance(limit, int) or limit < 0:
                raise ValueError("Record limit must be a nonnegative integer.")
            sql = "SELECT * FROM (" + sql + " ORDER BY id DESC LIMIT ?) ORDER BY id"
            args.append(limit)
        else:
            sql += " ORDER BY id"
        for row in self.db.execute(sql, args):
            item = dict(row)
            item["data"] = json.loads(item["data"])
            yield item

    def records(self, agent_id=None, limit=None):
        return list(self._record_rows(agent_id, limit))

    def export(self, directory):
        """Export one consistent SQLite snapshot; existing output files are preserved."""
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        created = []
        names = ("agents.csv", "records.csv", "frames.jsonl", "report.txt")
        from contextlib import ExitStack
        try:
            with self._transaction(write=False), ExitStack() as stack:
                files = []
                for name in names:
                    path = root / name
                    files.append(stack.enter_context(path.open("x", encoding="utf-8", newline="")))
                    created.append(path)
                agents = self.agents()
                fields = ["id", "name", "comparison", "cohort", "strategy", "source", "status",
                          "initial", "cash", "equity", "pnl", "return_pct", "realized", "unrealized",
                          "fees", "spread_cost", "slippage_cost", "operating_cost", "drawdown_pct",
                          "fills", "frames", "first_frame", "last_frame", "target", "first_target_frame",
                          "exposure_pct", "max_loss_pct", "cost_per_frame", "positions", "engine", "rules"]
                summary = csv.DictWriter(files[0], fields)
                summary.writeheader()
                report = files[3]
                report.write("Accessible Finances — simulated research results\n\n")
                report.write("USD. Equity uses current bids and charges modeled operating costs. "
                             "Unquoted contracts carry a zero mark pending observation. "
                             "Review fees, exposure and observation windows before comparing rows. "
                             "Regard a shared path as one market sample.\n\n")
                for a in agents:
                    summary.writerow({**a, "positions": json.dumps(a["positions"]),
                                      "rules": json.dumps(a["rules"]) if a.get("rules") else ""})
                    report.write(f"Agent {a['id']}, {a['name']}, {a['cohort']}, {a['source']}, {a['status']}. "
                                 f"Starting ${a['initial']}, equity ${D(a['equity']):.2f}, "
                                 f"net change ${D(a['pnl']):.2f} ({D(a['return_pct']):.2f}%). "
                                 f"Maximum drawdown {D(a['drawdown_pct']):.2f}%. "
                                 f"{a['fills']} fills across {a['frames']} frames. "
                                 f"Comparison {a['comparison'] or 'individual'}.\n")
                ledger = csv.DictWriter(files[1], ["id", "agent_id", "timestamp", "kind", "detail", "data"])
                ledger.writeheader()
                for event in self._record_rows():
                    ledger.writerow({**event, "data": json.dumps(event["data"], sort_keys=True)})
                for row in self.db.execute("SELECT frame FROM frames ORDER BY source,key"):
                    files[2].write(row[0] + "\n")
        except BaseException:
            for path in created:
                path.unlink()
            raise
        return [str(path) for path in created]
