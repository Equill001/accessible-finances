"""Shadow-order check: what a real bot would have sent, and whether paper fills were realistic.

Nothing here can send an order; there is no order code anywhere in this project. For every
simulated fill, this rebuilds the order ticket a real bot would have sent at the moment of its
decision (venue, contract, side, limit price, quantity, fee), using the quote the agent actually
saw. It then asks three questions of the recorded data:

1. Was enough quantity displayed at that price for the order? (depth)
2. Was the quote fresh when the decision was made? (age)
3. Did paper trading assume a better or worse price than the one the agent saw? (price gap)

A real bot sends its order seconds after deciding, at roughly the price it saw. The lab instead
fills at the next observation, a minute or more later, to avoid using information from the
future. If those later prices were systematically better than the seen ones, paper results
flatter the strategy, and real results would be worse by about the total gap.
"""
from decimal import Decimal
import json

from finance_lab.engine import fee, instant, time_key

MAX_QUOTE_AGE = 120
VENUE = {"prediction": "Kalshi", "spot": "Coinbase"}


def _money(value):
    value = Decimal(value)
    size = abs(value)
    if size < 1:
        cents = size * 100
        if cents < Decimal("0.05"):
            return "less than a tenth of a cent"
        return f"{cents:.1f} cents" if cents < 10 else f"{cents:.0f} cents"
    return f"${size:,.2f}"


def tickets(lab, source, agent_ids=None):
    """One shadow ticket per simulated fill, with its depth, age and price-gap checks."""
    frames = {row[0]: json.loads(row[1]) for row in lab.db.execute(
        "SELECT key, frame FROM frames WHERE source=?", (source,))}
    agents = {a["id"]: a for a in lab.agents() if a["source"] == source}
    wanted = set(agent_ids) if agent_ids else {i for i, a in agents.items() if a["strategy"] not in ("cash", "passive")}
    results = []
    for row in lab.db.execute("SELECT agent_id, timestamp, data FROM records WHERE kind='fill' ORDER BY id"):
        if row[0] not in wanted:
            continue
        fill = json.loads(row[2])
        seen_frame = frames.get(time_key(fill["signal_time"]))
        if seen_frame is None:
            continue
        quote = seen_frame[fill["market"]]
        if quote["symbol"] != fill["symbol"]:
            continue
        buy = fill["side"] == "buy"
        seen = Decimal(str(quote["ask"] if buy else quote["bid"]))
        depth = Decimal(str(quote["ask_size"] if buy else quote["bid_size"]))
        quantity, paper = Decimal(fill["quantity"]), Decimal(fill["price"])
        age = (instant(seen_frame["timestamp"]) - instant(quote["observed_at"])).total_seconds()
        # Positive gap: paper assumed a WORSE price than the agent saw (paper is pessimistic).
        gap_each = (paper - seen) if buy else (seen - paper)
        results.append({
            "agent": row[0], "agent_name": agents[row[0]]["name"], "decided_at": fill["signal_time"],
            "paper_fill_at": row[1], "venue": VENUE[fill["market"]], "market": fill["market"],
            "symbol": fill["symbol"], "side": fill["side"], "quantity": str(quantity),
            "limit_price": str(seen), "paper_price": str(paper),
            "estimated_fee": str(fee(seen, quantity, fill["market"], agents[row[0]].get("engine", "paper-v2"))),
            "depth_ok": quantity <= depth, "displayed_quantity": str(depth),
            "quote_age_seconds": round(age, 1), "fresh": age <= MAX_QUOTE_AGE,
            "gap_each": str(gap_each), "gap_total": str(gap_each * quantity),
            "delay_seconds": round((instant(row[1]) - instant(fill["signal_time"])).total_seconds(), 1),
        })
    return results


def ticket_text(t):
    noun = "YES contracts of" if t["market"] == "prediction" else "BTC as"
    price = (f"{Decimal(t['limit_price']) * 100:.0f} cents" if t["market"] == "prediction"
             else f"${Decimal(t['limit_price']):,.2f}")
    return (f"Would have sent to {t['venue']}: {t['side']} {t['quantity']} {noun} {t['symbol']}, "
            f"limit {price}, estimated fee {_money(t['estimated_fee'])}.")


def report(lab, source="live", agent_ids=None):
    rows = tickets(lab, source, agent_ids)
    if not rows:
        return {"orders": 0, "tickets": [], "text": (
            "Shadow check: no simulated trades to check yet in this source. No order is ever sent; "
            "this check rebuilds what a real bot would have sent, once agents have traded.")}
    count = len(rows)
    thin = [r for r in rows if not r["depth_ok"]]
    stale = [r for r in rows if not r["fresh"]]
    total_gap = sum((Decimal(r["gap_total"]) for r in rows), Decimal(0))
    delay = sum(r["delay_seconds"] for r in rows) / count
    lines = [f"Shadow check of {count} simulated trades. No order was or can be sent. These are the orders a real "
             "bot would have sent at the moment it decided, at the price it saw."]
    lines.append(f"Enough quantity displayed for the order: {count - len(thin)} of {count}."
                 + ((f" {len(thin)} order was" if len(thin) == 1 else f" {len(thin)} orders were")
                    + " larger than the displayed quantity, so a real order could have filled only in part."
                    if thin else ""))
    lines.append(f"Quote fresh when deciding, under {MAX_QUOTE_AGE} seconds old: {count - len(stale)} of {count}.")
    lines.append(f"Paper trading filled each order on average {delay / 60:.1f} minutes after the decision, at the "
                 "next observation. A real bot would act within seconds.")
    if total_gap > 0:
        lines.append(f"Paper prices were worse than the prices the agents saw, by {_money(total_gap)} in total. "
                     "Paper results are probably a little pessimistic.")
    elif total_gap < 0:
        lines.append(f"Paper prices were better than the prices the agents saw, by {_money(total_gap)} in total. "
                     "Paper results probably flatter the strategies, and real results could be worse by about that much.")
    else:
        lines.append("Paper prices matched the prices the agents saw.")
    by_agent = {}
    for r in rows:
        by_agent.setdefault(r["agent_name"], Decimal(0))
        by_agent[r["agent_name"]] += Decimal(r["gap_total"])
    if len(by_agent) > 1:
        lines.append("Price gap by agent, positive meaning paper was pessimistic: " + "; ".join(
            f"{name} {'plus' if gap >= 0 else 'minus'} {_money(gap)}" for name, gap in by_agent.items()) + ".")
    lines.append("Most recent orders: " + " ".join(ticket_text(t) for t in rows[-3:]))
    return {"orders": count, "thin": len(thin), "stale": len(stale), "gap_total": str(total_gap),
            "tickets": rows, "text": "\n".join(lines)}
