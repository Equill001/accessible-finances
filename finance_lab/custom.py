"""Describe a strategy in your own words; the lab turns it into checked rules, reads them back,
and tests them beside a coin-flip control and holding cash.

Words become data from the engine's fixed vocabulary (engine.RULE_KINDS), never code. The
reading is done by plain rules first. If they find nothing, the optional local AI may suggest a
reading, which goes through the same checks. Either way the rules are read back in the lab's own
words before anything runs, and starting one needs the words "I understand".
"""
from datetime import datetime, timezone
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from finance_lab.engine import Lab, check_rules, RULE_KINDS, now
from finance_lab.markets import fixture_frames

NUM = r"(\d+(?:\.\d+)?)"
CENTS = r"\s*(?:cents?|c\b|¢)"
PCT = r"\s*(?:%|percent\b|per cent\b)"
MIN = r"\s*(?:minutes?|mins?)\b"
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25,
                "thirty": 30, "forty": 40, "forty five": 45, "fifty": 50, "sixty": 60, "seventy": 70,
                "seventy five": 75, "eighty": 80, "ninety": 90, "half a": 0.5, "a half": 0.5}
MIN_RECORDED = 60
TRIES_NAME = "strategy_tries.jsonl"

BUY_PATTERNS = (  # order matters: each match is removed before the next pattern looks
    ("edge_above", r"(?:fair|worth|estimate|model)[^.;]*?(?:by|of)\s+(?:more than\s+|at least\s+|over\s+)?" + NUM + CENTS),
    ("edge_above", r"edge of\s+(?:more than\s+|at least\s+)?" + NUM + CENTS),
    ("edge_above", NUM + CENTS + r"\s+(?:below|under|less than)\s+(?:the\s+|its\s+)?(?:fair|estimate|what it'?s worth)"),
    ("btc_up_pct", r"(?:bitcoin|btc)\s+(?:has\s+|is\s+)?(?:rose|rises|risen|goes up|went up|up|jumps|jumped|climbs|climbed|gains|gained)\s+(?:by\s+)?(?:more than\s+|at least\s+|over\s+)?" + NUM + PCT),
    ("btc_down_pct", r"(?:bitcoin|btc)\s+(?:has\s+|is\s+)?(?:fell|falls|fallen|drops|dropped|goes down|went down|down|dips|dipped|loses|lost)\s+(?:by\s+)?(?:more than\s+|at least\s+|over\s+)?" + NUM + PCT),
    ("minutes_left_above", r"(?:more than|at least|over)\s+" + NUM + MIN + r"\s*(?:are\s+|is\s+)?(?:left|before|until|to go|remain)"),
    ("minutes_left_below", r"(?:less than|fewer than|within|under)\s+" + NUM + MIN + r"\s*(?:are\s+|is\s+)?(?:left|before|until|to go|remain|of)"),
    ("minutes_left_below", r"(?:in the\s+)?last\s+" + NUM + MIN),
    ("minutes_left_below", NUM + MIN + r"\s+before\s+(?:the\s+|it\s+)?(?:close|closes|end|hour|expir)"),
    ("price_below", r"(?:below|under|less than|cheaper than|at most|no more than)\s+" + NUM + CENTS),
    ("price_below", NUM + CENTS + r"\s+or (?:less|lower|cheaper)"),
    ("price_above", r"(?:above|over|more than|at least|higher than)\s+" + NUM + CENTS),
)
SELL_PATTERNS = (
    ("profit_pct", r"(?:profit|gain|up)\s+(?:of\s+)?" + NUM + PCT),
    ("profit_pct", NUM + PCT + r"\s*(?:of\s+)?(?:profit|gain|higher|up)"),
    ("loss_pct", r"(?:loss|down|lose|losing|lost)\s+(?:of\s+)?" + NUM + PCT),
    ("loss_pct", NUM + PCT + r"\s*(?:of\s+)?(?:loss|lower|down)"),
    ("profit_cents", r"(?:profit|gain|up)\s+(?:of\s+)?" + NUM + CENTS),
    ("profit_cents", NUM + CENTS + r"\s*(?:of\s+)?(?:profit|gain|higher|more|up)"),
    ("profit_cents", r"(?:make|makes|made)\s+" + NUM + CENTS),
    ("loss_cents", r"(?:loss|down|lose|loses|losing|lost)\s+(?:of\s+)?" + NUM + CENTS),
    ("loss_cents", NUM + CENTS + r"\s*(?:of\s+)?(?:loss|lower|less|down)"),
    ("minutes_left_below", r"(?:in the\s+)?last\s+" + NUM + MIN),
    ("minutes_left_below", r"(?:less than|fewer than|within|under)\s+" + NUM + MIN),
    ("minutes_left_below", NUM + MIN + r"\s+before"),
    ("price_above", r"(?:above|over|more than|reaches|hits|gets to|rises to)\s+" + NUM + CENTS),
)
SELL_START = re.compile(r"\b(sell|exit|get out|take (?:the |my )?profits?|cash out|close (?:the |my )?position)\b")
HOLD = re.compile(r"\bhold\b[^.;]*\b(settle|settles|settlement|expire|expires|the end|close|closes)\b")


def _normalize(text):
    text = " " + text.lower().replace("’", "'") + " "
    text = re.sub(r"\$0?\.(\d{2})\b", r"\1 cents", text)
    for word in sorted(NUMBER_WORDS, key=len, reverse=True):
        text = re.sub(rf"\b{word}\b", str(NUMBER_WORDS[word]), text)
    return re.sub(r"\s+", " ", text)


def _find(patterns, clause):
    found = []
    for kind, pattern in patterns:
        while True:
            match = re.search(pattern, clause)
            if not match:
                break
            value = float(match.group(1))
            found.append({"kind": kind, "value": int(value) if value == int(value) else value})
            clause = clause[:match.start()] + " ; " + clause[match.end():]
    return found


def read_words(text):
    """Plain-rule reading of a strategy. Returns (spec, questions); spec is None if not ready."""
    words = " ".join(str(text).split())[:2000]
    if not words:
        return None, ["Describe when the agent should buy, and when it should sell."]
    norm = _normalize(words)
    if re.search(r"kalshi|contract|prediction|\byes\b|odds|\bcents?\b|¢", norm):
        market = "prediction"
    elif re.search(r"bitcoin|btc|crypto", norm):
        market = "spot"
    else:
        market = None
    split = SELL_START.search(norm)
    buy_clause, sell_clause = (norm[:split.start()], norm[split.start():]) if split else (norm, "")
    if market == "spot":  # "it" and "the price" can only mean Bitcoin here
        buy_clause = re.sub(r"\b(?:it|the price|its price|price)\b", "bitcoin", buy_clause)
    buy = _find(BUY_PATTERNS, buy_clause)
    sell = _find(SELL_PATTERNS, sell_clause)
    questions = []
    if market is None:
        questions.append("Should this trade Kalshi Bitcoin contracts, or Bitcoin itself?")
    if not buy:
        questions.append("When exactly should it buy? Use numbers, for example: when the price is below "
                         "30 cents, or when Bitcoin has fallen more than 1 percent in the last hour.")
    if split and not sell and not HOLD.search(sell_clause):
        questions.append("When should it sell? For example: at a 10-cent profit, at a 15-cent loss, or say "
                         "hold until it settles.")
    if market == "spot" and not sell and not questions:
        questions.append("When should it sell the Bitcoin? For example: at a 2 percent profit or a 1 percent loss.")
    if questions or market is None:
        return None, questions
    spec = {"market": market, "buy": buy, "sell": sell, "words": words, "read_by": "rules"}
    try:
        check_rules(spec)
    except ValueError as exc:
        return None, [str(exc)]
    return spec, []


def ai_read_words(ai, text):
    """Optional: ask the local AI for a reading in the same vocabulary. Checked like any other."""
    system = ("You turn a description of a pretend-money trading strategy into JSON. Return only JSON: "
              '{"market": "prediction" or "spot", "buy": [{"kind": ..., "value": number}], '
              '"sell": [{"kind": ..., "value": number}]}. '
              f"Buy kinds: {', '.join(RULE_KINDS['buy'])}. Sell kinds: {', '.join(RULE_KINDS['sell'])}. "
              "Prices are in cents, moves and profits for Bitcoin in percent, times in minutes. "
              "prediction means Kalshi Bitcoin contracts; spot means Bitcoin itself. "
              "If the description does not give clear numbers, return {\"market\": null}.")
    try:
        data = json.loads(ai.chat(system, str(text)[:2000], json_mode=True))
        spec = {"market": data.get("market"), "buy": data.get("buy"), "sell": data.get("sell") or [],
                "words": " ".join(str(text).split())[:2000], "read_by": "local AI"}
        check_rules(spec)
        return spec
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _n(value):
    return f"{float(value):g}"


BUY_WORDS = {
    "price_below": lambda v: f"its price is below {_n(v)} cents",
    "price_above": lambda v: f"its price is above {_n(v)} cents",
    "edge_above": lambda v: f"the lab's fair-chance estimate is more than {_n(v)} cents above its price",
    "minutes_left_above": lambda v: f"more than {_n(v)} minutes are left before it closes",
    "minutes_left_below": lambda v: f"fewer than {_n(v)} minutes are left before it closes",
    "btc_up_pct": lambda v: f"Bitcoin has risen more than {_n(v)} percent in the last hour",
    "btc_down_pct": lambda v: f"Bitcoin has fallen more than {_n(v)} percent in the last hour",
}
SELL_WORDS = {
    "profit_cents": lambda v: f"it is worth {_n(v)} cents more than you paid, fees included",
    "loss_cents": lambda v: f"it is worth {_n(v)} cents less than you paid, fees included",
    "price_above": lambda v: f"its price rises above {_n(v)} cents",
    "minutes_left_below": lambda v: f"fewer than {_n(v)} minutes are left before it closes",
    "profit_pct": lambda v: f"it is worth {_n(v)} percent more than you paid, fees included",
    "loss_pct": lambda v: f"it is worth {_n(v)} percent less than you paid, fees included",
}


def describe(spec, exposure_pct=None):
    """The lab's own reading of the rules, in plain words. This, not the original words, is what runs."""
    contract = spec["market"] == "prediction"
    thing = "a Kalshi Bitcoin contract, the YES side," if contract else "Bitcoin"
    lines = [f"Here is how the lab reads your strategy. Buy {thing} when "
             + ("all of these are true: " if len(spec["buy"]) > 1 else "")
             + "; ".join(BUY_WORDS[c["kind"]](c["value"]) for c in spec["buy"]) + "."]
    if spec["sell"]:
        lines.append(("Sell when any one of these happens: " if len(spec["sell"]) > 1 else "Sell when ")
                     + "; ".join(SELL_WORDS[c["kind"]](c["value"]) for c in spec["sell"]) + "."
                     + (" Otherwise it holds the contract until it settles at $1 or nothing." if contract else ""))
    else:
        lines.append("It never sells early. It holds each contract until it settles at $1 or nothing."
                     if contract else "It never sells. It holds the Bitcoin until the loss limit stops it.")
    if exposure_pct is not None:
        lines.append(f"Each purchase uses up to {_n(exposure_pct)} percent of the agent's money.")
    lines.append("It pays the same fees as every agent: " + ("Kalshi's published fee on each contract." if contract
                                                           else "Coinbase's 0.6 percent on each trade."))
    lines.append("If anything you said is missing from this reading, the lab did not understand it and will not use it.")
    if spec.get("read_by") == "local AI":
        lines.append("Your local AI suggested this reading because the plain rules could not find numbers. "
                     "Check it carefully; AI can misread.")
    return "\n".join(lines)


def understand(text, ai=None):
    """Read words into rules. Returns {"ready", "spec", "text", "questions"}."""
    spec, questions = read_words(text)
    if spec is None and ai is not None and ai.choose():
        spec = ai_read_words(ai, text)
        if spec:
            questions = []
    if spec is None:
        return {"ready": False, "spec": None, "questions": questions,
                "text": "I could not turn that into exact rules yet. " + " ".join(questions)}
    return {"ready": True, "spec": spec, "questions": [], "text": describe(spec)}


def _recorded_frames(database):
    """Every live observation recorded so far, relabelled for a retrospective test."""
    path = Path(database)
    if not path.exists():
        return []
    lab = Lab(str(path))
    try:
        rows = lab.db.execute("SELECT frame FROM frames WHERE source='live' ORDER BY key").fetchall()
    finally:
        lab.close()
    return [{**json.loads(row[0]), "source": "replay"} for row in rows]


def _money(value, signed=False):
    value = Decimal(value)
    text = f"${abs(value):,.2f}"
    return ("minus " if signed and value < 0 else "") + text


def _log_try(database, entry):
    path = Path(database).parent / TRIES_NAME
    try:
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
        return len(lines) + 1
    except OSError:
        return None


def test_strategy(spec, database, *, capital="25", exposure_pct=None, max_loss_pct=100):
    """Run the rules beside a coin-flip control and cash on recorded prices, or on practice data."""
    check_rules(spec)
    recorded = _recorded_frames(database)
    practice = len(recorded) < MIN_RECORDED
    frames = [{**f, "source": "fixture"} for f in fixture_frames()] if practice else recorded
    lab = Lab(":memory:")
    try:
        ids = lab.create_custom(spec, "test", capital, "fixture" if practice else "replay",
                                exposure_pct=exposure_pct, max_loss_pct=max_loss_pct)
        for frame in frames:
            lab.step(frame)
        agents = {a["id"]: a for a in lab.agents()}
    finally:
        lab.close()
    yours, control, cash = (agents[i] for i in ids)
    hours = 0.0
    if not practice:
        start = datetime.fromisoformat(frames[0]["timestamp"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(frames[-1]["timestamp"].replace("Z", "+00:00"))
        hours = (end - start).total_seconds() / 3600
    over_cash = Decimal(yours["equity"]) - Decimal(cash["equity"])
    over_control = Decimal(yours["equity"]) - Decimal(control["equity"])
    tries = _log_try(database, {"time": now(), "words": spec.get("words", ""), "rules": {
        k: spec[k] for k in ("market", "buy", "sell")}, "data": "practice" if practice else "recorded",
        "observations": len(frames), "over_cash": str(over_cash), "trades": yours["fills"],
        "id": hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]})
    lines = []
    if practice:
        lines.append(f"Tested on practice data, because fewer than {MIN_RECORDED} live observations are recorded so "
                     "far. Practice data is made up: this checks that the rules run, not whether they work.")
    else:
        span = f"{hours / 24:.1f} days" if hours >= 24 else f"{hours:.1f} hours"
        lines.append(f"Tested on {len(frames):,} recorded live observations covering {span}. Pretend money.")
    lines.append(f"Your strategy made {yours['fills']} trades and ended at {_money(yours['equity'])} from "
                 f"{_money(capital)}: {_money(yours['pnl'], True)}, {'minus ' if Decimal(yours['return_pct']) < 0 else ''}"
                 f"{abs(Decimal(yours['return_pct'])):.1f} percent, after "
                 f"{_money(yours['fees'])} in fees.")
    lines.append(f"Compared with holding cash: {'ahead' if over_cash >= 0 else 'behind'} by {_money(abs(over_cash))}. "
                 f"Compared with the coin-flip control: {'ahead' if over_control >= 0 else 'behind'} by "
                 f"{_money(abs(over_control))}.")
    if yours["fills"] < 30:
        lines.append(f"With only {yours['fills']} trades, luck can easily explain any result.")
    lines.append("Caution: trying many ideas on the same recording will make one look good by chance. The fair "
                 "test is new prices going forward, so start it as a live paper experiment if it still interests you."
                 + (f" This is idea number {tries} tried in this lab; the research write-up lists them all."
                    if tries else ""))
    return {"practice": practice, "observations": len(frames), "trades": yours["fills"],
            "over_cash": str(over_cash), "over_control": str(over_control), "tries": tries,
            "text": describe(spec, exposure_pct) + "\n\n" + "\n".join(lines)}


CONSENT = re.compile(r"\bi\s+(do\s+)?understand\b", re.IGNORECASE)


def start_strategy(lab, spec, *, name, consent, capital="25", exposure_pct=None, max_loss_pct=100):
    """Start the rules as a live paper experiment. Needs the words "I understand"."""
    if not CONSENT.search(str(consent or "")):
        raise ValueError('To start, say "I understand" after hearing how the strategy works and how it can lose.')
    check_rules(spec)
    name = " ".join(str(name or "").split())[:80] or "my rules"
    ids = lab.create_custom(spec, name, capital, "live", exposure_pct=exposure_pct, max_loss_pct=max_loss_pct)
    reading = describe(spec, exposure_pct)
    with lab._transaction():
        lab._record(ids[0], now(), "lifecycle", "Owner consent recorded.", {
            "consent": str(consent)[:200], "reading": reading,
            "sha256": hashlib.sha256(reading.encode()).hexdigest(), "words": spec.get("words", "")})
    return {"agents": ids, "text": (
        f"Started a live paper experiment: Your strategy: {name}, a coin-flip control, and holding cash, "
        f"{_money(capital)} each in pretend money. It runs whenever live prices are recorded. "
        f"Losses stop it at a {_n(max_loss_pct)} percent loss.\n" + reading)}
