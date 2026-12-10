"""Plain-language evaluation of a comparison against pre-registered criteria (experiment E1).

Nothing here changes an experiment. It reads the stored agents, records and frames, and
answers four fixed questions for each strategy agent:

1. Did it end above holding cash, after every cost?
2. Did it end above the random no-skill control that trades the same market?
3. Did it complete at least 30 trades?
4. Was its result the same sign in the first and second half of its observation window?

It also re-runs many random no-skill agents on exactly the same recorded observations
(a "random-entry null"), so one lucky or unlucky control does not decide the answer, and it
reports how much of the result would remain if trading costs were twice as high.

Every verdict is "supported" only if all four pre-registered criteria hold. Anything less
is "not supported". Synthetic practice data is never evidence and is labeled as such.
"""
import json
from datetime import timedelta
from decimal import Decimal as D

from finance_lab.engine import Lab, instant, plain

MIN_TRADES = 30
DEFAULT_CONTROLS = 20
MAX_CONTROLS = 200
GAP = timedelta(minutes=5)  # a longer wait between observations counts as a gap in the data
# The random control trades whichever markets its group may trade. Strategy agents that
# read both markets are compared with random agents that trade the same markets.
CONTROL_COHORT = {"prediction-informed": "prediction", "crypto-informed": "crypto",
                  "hybrid": "hybrid", "prediction": "prediction", "crypto": "crypto"}


def _money(value):
    value = D(str(value))
    return f"{'minus ' if value < 0 else ''}${abs(value):,.2f}"


def _equity_series(lab, agent_id):
    return [(r["timestamp"], D(r["data"]["equity"]))
            for r in lab.records(agent_id=agent_id) if r["kind"] == "valuation"]


def split_half(series, initial):
    """Change in equity over the first and second half of the observation window, by time."""
    if len(series) < 4:
        return None
    start, end = instant(series[0][0]), instant(series[-1][0])
    middle = start + (end - start) / 2
    mid_equity = initial
    for stamp, equity in series:
        if instant(stamp) <= middle:
            mid_equity = equity
    return mid_equity - initial, series[-1][1] - mid_equity


def gaps(frames):
    """Count waits longer than five minutes between consecutive observations, and the longest."""
    count, longest = 0, timedelta(0)
    for a, b in zip(frames, frames[1:]):
        wait = instant(b["timestamp"]) - instant(a["timestamp"])
        if wait > GAP:
            count += 1
            longest = max(longest, wait)
    return count, longest


def hold_reasons(lab, agent_id):
    """How often the agent waited for each recorded reason (for example, not enough history)."""
    tally = {}
    for r in lab.records(agent_id=agent_id):
        if r["kind"] == "decision":
            reason = r["data"].get("notes", {}).get("reason")
            if reason:
                tally[reason] = tally.get(reason, 0) + 1
    return tally


def random_null(frames, agent, controls):
    """Final equity of ``controls`` random no-skill agents run on the same observations and costs."""
    cohort = CONTROL_COHORT.get(agent["cohort"])
    if not frames or cohort is None or controls <= 0:
        return []
    sim = Lab(":memory:")
    try:
        source = frames[0]["source"]
        ids = []
        for n in range(controls):
            agent_id = sim.create(f"Random {n + 1}", cohort, agent["initial"], "random", source,
                                  exposure_pct=agent["exposure_pct"], max_loss_pct=agent["max_loss_pct"])
            row = sim.db.execute("SELECT config FROM agents WHERE id=?", (agent_id,)).fetchone()
            config = {**json.loads(row["config"]), "engine": agent.get("engine", "paper-v1"),
                      "seed": f"null-{agent['id']}-{n}"}
            sim.db.execute("UPDATE agents SET config=? WHERE id=?", (json.dumps(config), agent_id))
            sim.set_status(agent_id, "running")
            ids.append(agent_id)
        for frame in frames:
            sim.step(frame)
        return [D(a["equity"]) for a in sim.agents()]
    finally:
        sim.close()


def _frames_for(lab, agent):
    if not agent["first_frame"]:
        return []
    start, end = instant(agent["first_frame"]), instant(agent["last_frame"])
    rows = lab.db.execute("SELECT frame FROM frames WHERE source=? ORDER BY key", (agent["source"],))
    return [f for f in (json.loads(r[0]) for r in rows) if start <= instant(f["timestamp"]) <= end]


def evaluate(lab, source="live", comparison=None, controls=DEFAULT_CONTROLS):
    """Evaluate every strategy agent in one comparison. Returns a dictionary with plain text."""
    if not 0 <= controls <= MAX_CONTROLS:
        raise ValueError(f"Choose between 0 and {MAX_CONTROLS} random controls.")
    agents = [a for a in lab.agents() if a["source"] == source and a["comparison"]]
    if comparison:
        agents = [a for a in agents if a["comparison"] == comparison]
    elif agents:
        comparison = agents[-1]["comparison"]  # the most recent comparison
        agents = [a for a in agents if a["comparison"] == comparison]
    if not agents:
        return {"comparison": None, "results": [],
                "text": "There is no matched comparison in this source to evaluate yet."}
    cash = next((a for a in agents if a["cohort"] == "cash"), None)
    frames = _frames_for(lab, max(agents, key=lambda a: a["frames"]))
    gap_count, longest = gaps(frames)
    results, lines = [], []
    if source == "fixture":
        lines.append("Practice data is synthetic. These answers test the software only. They are not evidence.")
    lines.append(f"Evaluation of the comparison started with {len(agents)} agents, "
                 f"over {len(frames)} observations.")
    if gap_count:
        hours = longest.total_seconds() / 3600
        lines.append(f"The data has {gap_count} gaps longer than five minutes. The longest was {hours:.1f} hours. "
                     "Gaps usually mean the Mac was asleep or offline.")
    for a in agents:
        if a["strategy"] in ("cash", "passive", "random"):
            continue
        initial = D(a["initial"])
        equity = D(a["equity"])
        control = next((b for b in agents if b["strategy"] == "random"
                        and b["cohort"] == CONTROL_COHORT.get(a["cohort"])), None)
        halves = split_half(_equity_series(lab, a["id"]), initial)
        checks = {
            "beats_cash": bool(cash) and equity > D(cash["equity"]),
            "beats_random_control": bool(control) and equity > D(control["equity"]),
            "enough_trades": a["fills"] >= MIN_TRADES,
            "same_sign_both_halves": bool(halves) and (all(h > 0 for h in halves)
                                                       or all(h < 0 for h in halves)),
        }
        null = random_null(_frames_for(lab, a), a, controls)
        as_good = sum(1 for e in null if e >= equity)
        costs = D(a["fees"]) + D(a["spread_cost"]) + D(a["slippage_cost"])
        doubled = D(a["pnl"]) - costs
        supported = all(checks.values())
        result = {"id": a["id"], "name": a["name"], "supported": supported, "checks": checks,
                  "pnl": plain(D(a["pnl"])), "fills": a["fills"],
                  "halves": [plain(h) for h in halves] if halves else None,
                  "random_null": {"controls": len(null), "as_good_or_better": as_good},
                  "pnl_if_costs_doubled": plain(doubled), "hold_reasons": hold_reasons(lab, a["id"])}
        results.append(result)
        text = [f"{a['name']}: {'SUPPORTED' if supported else 'not supported'}.",
                f"Net result {_money(a['pnl'])} after costs, with {a['fills']} trade{'' if a['fills'] == 1 else 's'}."]
        text.append("It ended above holding cash." if checks["beats_cash"] else "It did not end above holding cash.")
        if control:
            text.append("It beat the random control." if checks["beats_random_control"]
                        else "It did not beat the random control.")
        else:
            text.append("There is no random control in this comparison.")
        if not checks["enough_trades"]:
            text.append(f"It needs at least {MIN_TRADES} trades. Too few to tell skill from luck.")
        if halves:
            text.append(f"First half {_money(halves[0])}, second half {_money(halves[1])}. "
                        + ("Same direction in both halves." if checks["same_sign_both_halves"]
                           else "The halves disagree, so the result is not consistent."))
        else:
            text.append("Not enough observations to compare the two halves.")
        if null:
            text.append(f"{as_good} of {len(null)} random no-skill runs on the same prices did as well or better.")
        text.append(f"If trading costs were twice as high, the result would be {_money(doubled)}.")
        if result["hold_reasons"]:
            reason, count = max(result["hold_reasons"].items(), key=lambda item: item[1])
            text.append(f"Most common reason for waiting ({count} times): {reason}")
        lines.append(" ".join(text))
    lines.append("Support means all four pre-registered tests passed. Even then, one collection period is one "
                 "sample. It would justify a longer repeated run, not real money.")
    return {"comparison": comparison, "source": source, "observations": len(frames),
            "gaps": gap_count, "results": results, "text": "\n\n".join(lines)}
