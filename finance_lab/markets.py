"""Read-only market observations for the paper laboratory.

Three sources produce the same paired frame (Bitcoin spot plus one YES contract):

* ``fixture_frames``: a fixed, synthetic offline series for demonstrations and tests.
  It is not market data and says nothing about real profitability.
* ``live_frame``: one prospective observation from public, unauthenticated feeds
  (Coinbase Exchange level-1 book and Kalshi market list). No account, key or
  order endpoint is used, and nothing here can place a transaction.
* ``replay_frames``: recorded live observations re-read from a JSON Lines file.

Every function either returns frames that pass ``engine.validate`` or raises a
``ValueError``/``RuntimeError`` with a plain-language explanation. Missing,
stale or malformed data never becomes a frame.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import math
from pathlib import Path
import random
import urllib.error
import urllib.parse
import urllib.request

from finance_lab.engine import instant, plain, validate

COINBASE_BOOK = "https://api.exchange.coinbase.com/products/BTC-USD/book?level=1"
KALSHI_MARKETS = "https://api.elections.kalshi.com/trade-api/v2/markets"
KALSHI_SERIES = "KXBTCD"  # Daily "Bitcoin above a strike" contracts; settles on CF Benchmarks BRTI.
USER_AGENT = "accessible-finances-paper-lab/0.2"
MAX_BYTES = 2_000_000
MAX_PAGES = 10
MIN_TIME_TO_CLOSE = timedelta(minutes=10)
MAX_REPLAY_BYTES = 200_000_000
FIXTURE_START = datetime(2026, 1, 5, 14, 0, tzinfo=timezone.utc)
FIXTURE_STEPS = 48
FIXTURE_INTERVAL = timedelta(minutes=5)
FIXTURE_SEED = 20260105


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _cents(value):
    return plain(Decimal(value).quantize(Decimal("0.01")))


# --- Synthetic offline series -------------------------------------------------

def fixture_frames():
    """Yield the same 48 synthetic five-minute frames on every call.

    Bitcoin follows a seeded random walk. Each hour has its own clearly labeled
    synthetic contract ("Will the synthetic price be above the strike at the top of
    the hour?") whose YES quote follows a simple logistic of distance to strike, so
    the series includes contract rollovers. These are demonstration numbers only.
    """
    rng = random.Random(FIXTURE_SEED)
    price = 60000.0
    listed = None  # (symbol, strike) of the current hourly contract
    for step in range(FIXTURE_STEPS):
        when = FIXTURE_START + step * FIXTURE_INTERVAL
        price *= math.exp(rng.gauss(0, 0.0015))
        half_spread = max(0.01, round(price * 0.00002, 2))
        bid, ask = round(price - half_spread, 2), round(price + half_spread, 2)
        hour = when.replace(minute=0, second=0, microsecond=0)
        closes = hour + timedelta(hours=1)
        strike = 60000 + 250 * round((price - 60000) / 250)
        settlements = []
        if step % 12 == 0:
            if listed:  # settle the previous hour's contract on the synthetic price at its close
                settlements.append({"symbol": listed[0], "result": "yes" if price > listed[1] else "no",
                                    "settled_at": _iso(when)})
            listed_strike = strike  # strike fixed when each hourly contract lists
        minutes_left = (closes - when).total_seconds() / 60
        scale = 0.002 * price * math.sqrt(max(minutes_left, 1) / 60)
        probability = 1 / (1 + math.exp(-(price - listed_strike) / scale))
        yes_bid = min(0.97, max(0.02, round(probability - 0.02, 2)))
        yes_ask = min(0.99, round(yes_bid + 0.03, 2))
        stamp = _iso(when)
        symbol = f"FIXTURE-BTC-{hour:%y%b%d%H}-T{listed_strike}".upper()
        listed = (symbol, listed_strike)
        frame = {
            "source": "fixture",
            "timestamp": stamp,
            "spot": {"symbol": "BTC-USD", "bid": _cents(bid), "ask": _cents(ask),
                     "bid_size": plain(Decimal(str(round(rng.uniform(0.05, 2.0), 8)))),
                     "ask_size": plain(Decimal(str(round(rng.uniform(0.05, 2.0), 8)))),
                     "observed_at": stamp},
            "prediction": {"symbol": symbol,
                           "title": f"Synthetic: Bitcoin above ${listed_strike:,} at {closes:%H:%M} UTC?",
                           "rules": "Synthetic demonstration contract. It does not exist on any exchange.",
                           "bid": _cents(yes_bid), "ask": _cents(yes_ask),
                           "bid_size": str(rng.randint(20, 400)), "ask_size": str(rng.randint(20, 400)),
                           "observed_at": stamp, "closes_at": _iso(closes), "strike": str(listed_strike)},
        }
        if settlements:
            frame["settlements"] = settlements
        yield frame


# --- Public live feeds ---------------------------------------------------------

def _get_json(url, opener=None):
    """GET one public HTTPS JSON document with a size and time limit."""
    if not url.startswith("https://"):
        raise RuntimeError("Only HTTPS market feeds are allowed.")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=10) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Market feed answered with HTTP status {exc.code}. No observation was recorded.") from None
    except (urllib.error.URLError, OSError):
        raise RuntimeError("Market feed is unreachable. Check the internet connection. No observation was recorded.") from None
    if len(body) > MAX_BYTES:
        raise RuntimeError("Market feed response was too large. No observation was recorded.")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise RuntimeError("Market feed returned unreadable data. No observation was recorded.") from None


def _positive(text):
    value = Decimal(str(text))
    if not value.is_finite() or value <= 0:
        raise ValueError
    return value


def parse_coinbase(book, received):
    """Level-1 book → spot quote. ``received`` is the local receipt time."""
    try:
        bid_price, bid_size = book["bids"][0][:2]
        ask_price, ask_size = book["asks"][0][:2]
        quote = {"symbol": "BTC-USD", "bid": plain(_positive(bid_price)), "ask": plain(_positive(ask_price)),
                 "bid_size": plain(_positive(bid_size)), "ask_size": plain(_positive(ask_size)),
                 "observed_at": _iso(received), "exchange_time": str(book.get("time", ""))}
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError):
        raise RuntimeError("Bitcoin feed did not include a complete best bid and ask. No observation was recorded.") from None
    if Decimal(quote["bid"]) > Decimal(quote["ask"]):
        raise RuntimeError("Bitcoin feed reported a crossed book. No observation was recorded.")
    return quote


def choose_contract(markets, now):
    """Pick the soonest-closing tradeable YES contract, nearest to even odds.

    Deterministic: ties break on ticker. Requires a quoted bid and ask with size on
    both sides and at least ten minutes before close.
    """
    candidates = []
    for m in markets:
        try:
            if m.get("status") not in ("active", "open"):
                continue
            closes = instant(m["close_time"])
            bid, ask = Decimal(m["yes_bid_dollars"]), Decimal(m["yes_ask_dollars"])
            bid_size, ask_size = Decimal(m["yes_bid_size_fp"]), Decimal(m["yes_ask_size_fp"])
        except (KeyError, TypeError, ValueError, ArithmeticError):
            continue
        if (closes - now < MIN_TIME_TO_CLOSE or not (0 < bid <= ask <= 1)
                or bid_size <= 0 or ask_size <= 0):
            continue
        candidates.append((closes, abs((bid + ask) / 2 - Decimal("0.5")), m["ticker"], m, bid, ask, bid_size, ask_size))
    if not candidates:
        return None
    closes, _, ticker, m, bid, ask, bid_size, ask_size = min(candidates, key=lambda c: c[:3])
    subtitle = m.get("yes_sub_title") or m.get("subtitle") or ""
    extra = {}
    if m.get("strike_type") == "greater" and isinstance(m.get("floor_strike"), (int, float)) and m["floor_strike"] > 0:
        extra["strike"] = plain(Decimal(str(m["floor_strike"])))
    return {**extra, "symbol": ticker, "title": f"{m.get('title', ticker)} {subtitle}".strip(),
            "rules": m.get("rules_primary", ""), "bid": plain(bid), "ask": plain(ask),
            "bid_size": plain(bid_size), "ask_size": plain(ask_size), "closes_at": _iso(closes)}


def kalshi_markets(series=KALSHI_SERIES, opener=None):
    markets, cursor = [], ""
    for _ in range(MAX_PAGES):
        query = {"series_ticker": series, "status": "open", "limit": "200"}
        if cursor:
            query["cursor"] = cursor
        page = _get_json(KALSHI_MARKETS + "?" + urllib.parse.urlencode(query), opener)
        if not isinstance(page, dict) or not isinstance(page.get("markets"), list):
            raise RuntimeError("Prediction feed returned an unexpected format. No observation was recorded.")
        markets.extend(m for m in page["markets"] if isinstance(m, dict))
        cursor = page.get("cursor") or ""
        if not cursor:
            break
    return markets


def kalshi_settlements(symbols, received, opener=None):
    """Look up published results for held contracts. Unsettled or unknown ones are left alone."""
    found = []
    for symbol in list(symbols)[:20]:
        if not isinstance(symbol, str) or not symbol.startswith(KALSHI_SERIES + "-"):
            continue
        reply = _get_json(KALSHI_MARKETS + "/" + urllib.parse.quote(symbol, safe=""), opener)
        market = reply.get("market") if isinstance(reply, dict) else None
        if (isinstance(market, dict) and market.get("ticker") == symbol
                and market.get("status") in ("finalized", "settled") and market.get("result") in ("yes", "no")):
            found.append({"symbol": symbol, "result": market["result"], "settled_at": _iso(received),
                          "settlement_ts": str(market.get("settlement_ts", ""))})
    return found


def live_frame(allow_spot=False, allow_prediction=False, *, settle=(), opener=None, clock=None):
    """Return one validated live frame, or raise. Requires explicit permission for both feeds."""
    if not (allow_spot and allow_prediction):
        raise ValueError("A live observation pairs both public feeds. Authorize both with "
                         "--allow-spot and --allow-prediction. Each contacts its provider and "
                         "records the public quote locally. No account or key is used.")
    clock = clock or (lambda: datetime.now(timezone.utc))
    book = _get_json(COINBASE_BOOK, opener)
    spot = parse_coinbase(book, clock())
    markets = kalshi_markets(opener=opener)
    received = clock()
    event = choose_contract(markets, received)
    if event is None:
        raise RuntimeError("No open Bitcoin contract currently has a two-sided quote with at least "
                           "ten minutes left. No observation was recorded.")
    event["observed_at"] = _iso(received)
    settlements = kalshi_settlements([s for s in settle if s != event["symbol"]], received, opener)
    frame = {"source": "live", "timestamp": _iso(clock()), "spot": spot, "prediction": event}
    if settlements:
        frame["settlements"] = settlements
    validate(frame)
    return frame


# --- Replay of recorded observations -----------------------------------------

def replay_frames(path):
    """Read recorded live frames (for example an export's frames.jsonl) for retrospective replay.

    Fixture frames are skipped because they are synthetic. Frames are returned in
    time order with exact duplicates removed; any invalid frame stops the replay.
    """
    path = Path(path)
    if path.stat().st_size > MAX_REPLAY_BYTES:
        raise ValueError("Recording is larger than 200 MB. Split it before replaying.")
    frames, skipped = {}, 0
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                frame = json.loads(line)
            except ValueError:
                raise ValueError(f"Line {number} of the recording is not valid JSON.") from None
            if not isinstance(frame, dict) or frame.get("source") not in ("live", "replay"):
                skipped += 1
                continue
            frame = {**frame, "source": "replay"}
            try:
                validate(frame)
            except ValueError as exc:
                raise ValueError(f"Line {number} of the recording is invalid. {exc}") from None
            key = instant(frame["timestamp"])
            body = json.dumps(frame, sort_keys=True)
            if key in frames and frames[key][1] != body:
                raise ValueError(f"Line {number} conflicts with another observation at the same time.")
            frames[key] = (frame, body)
    return [frames[k][0] for k in sorted(frames)]
