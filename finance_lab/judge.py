"""Judge experiment E1 against the rules registered before any live data, and count electricity.

The verdict is computed only from the four criteria written in EXPERIMENT_REGISTRY.md, so it
cannot be adjusted after seeing results:

1. the fair-value prediction agent ends above holding cash after all costs, electricity included;
2. it ends above the random (coin-flip) prediction control;
3. it completed at least 30 trades;
4. it beat holding cash in both the first and the second half of the collection period.

Electricity is estimated conservatively and charged in full to each agent, as if it ran alone:
the computer time of each recording (measured by the recorder) at an assumed power draw, plus,
if the owner says so, the power of keeping the Mac awake only for the lab.
"""
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path

COSTS_FILE = Path.home() / "Library/Application Support/Accessible Finances/costs.json"
DEFAULT_COSTS = {
    "price_per_kwh": "0.18",  # roughly the 2026 US residential average; use the price on your bill
    "busy_watts": "10",       # extra power while the lab is computing; generous for Apple silicon
    "awake_watts": "0",       # power of keeping the Mac awake only for the lab (0 if it is on anyway)
}
FALLBACK_CPU_SECONDS = Decimal("1.0")  # per observation, until the recorder has measured some
MIN_TRADES = 30
CENT = Decimal("0.01")
REFERENCE_SPREAD = Decimal("0.5")  # typical swing of one contract's result, in dollars, near even odds
MIN_CLOSED_FOR_ESTIMATE = 5


def _money(value, signed=False):
    """Dollars as they read aloud; amounts under a dollar in cents, so tiny costs stay visible."""
    value = Decimal(value)
    size = abs(value)
    if size < 1 and size:
        cents = size * 100
        text = ("less than a tenth of a cent" if cents < Decimal("0.05")
                else f"{cents:.1f} cents" if cents < 10 else f"{cents:.0f} cents")
    else:
        text = f"${size:,.2f}"
    return ("minus " if signed and value < 0 else "") + text


def _versus(value):
    value = Decimal(value)
    return f"ahead of cash by {_money(value)}" if value >= 0 else f"behind cash by {_money(value)}"


def load_costs(path=COSTS_FILE):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    costs = dict(DEFAULT_COSTS)
    for key in costs:
        if key in data:
            costs[key] = str(data[key])
    return costs


def save_costs(path=COSTS_FILE, **changes):
    costs = load_costs(path)
    limits = {"price_per_kwh": Decimal("5"), "busy_watts": Decimal("1000"), "awake_watts": Decimal("1000")}
    for key, value in changes.items():
        if value is None:
            continue
        try:
            amount = Decimal(str(value).strip().lstrip("$"))
        except ArithmeticError:
            amount = None
        if amount is None or not Decimal(0) <= amount <= limits[key]:
            raise ValueError({"price_per_kwh": "Enter your electricity price in dollars per kilowatt-hour, "
                                               "for example 0.15. Your bill shows it.",
                              "busy_watts": "Enter computing power in watts, from 0 to 1,000.",
                              "awake_watts": "Enter the Mac's awake power in watts, from 0 to 1,000."}[key])
        costs[key] = str(amount)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(costs, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return costs_text(costs)


def costs_text(costs):
    awake = Decimal(costs["awake_watts"])
    return (f"Electricity price ${Decimal(costs['price_per_kwh']):g} per kilowatt-hour. Computing counted at "
            f"{Decimal(costs['busy_watts']):g} watts while the lab works. "
            + (f"Keeping the Mac awake for the lab counted at {awake:g} watts."
               if awake else "The Mac is assumed to be on anyway, so keeping it awake is not charged."))


def measured_cpu_seconds(recorder_state):
    """Average computer time per recording, from the recorder's own log."""
    samples = []
    for name in ("log.1.jsonl", "log.jsonl"):
        try:
            lines = (Path(recorder_state) / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                if entry.get("outcome") == "recorded" and entry.get("cpu_seconds") is not None:
                    samples.append(Decimal(str(entry["cpu_seconds"])))
            except (ValueError, ArithmeticError, AttributeError):
                continue
    if not samples:
        return FALLBACK_CPU_SECONDS, 0
    return (sum(samples) / len(samples)), len(samples)


def electricity(observations, hours, costs, cpu_seconds):
    """Dollars of electricity: computing for each observation, plus staying awake if charged."""
    price = Decimal(costs["price_per_kwh"])
    computing_kwh = Decimal(observations) * cpu_seconds * Decimal(costs["busy_watts"]) / 3600 / 1000
    awake_kwh = Decimal(str(hours)) * Decimal(costs["awake_watts"]) / 1000
    return {"computing": computing_kwh * price, "awake": awake_kwh * price,
            "total": (computing_kwh + awake_kwh) * price, "kwh": computing_kwh + awake_kwh}


def _hours(first, last):
    from datetime import datetime
    if not first or not last:
        return Decimal(0)
    start = datetime.fromisoformat(first.replace("Z", "+00:00"))
    end = datetime.fromisoformat(last.replace("Z", "+00:00"))
    return Decimal(str(max(0.0, (end - start).total_seconds()) / 3600))


def _equity_at(lab, agent_id, moment):
    """Equity from the last valuation at or before ``moment`` (ISO time), else the starting balance."""
    row = lab.db.execute("""SELECT data FROM records WHERE agent_id=? AND kind='valuation' AND timestamp<=?
                            ORDER BY id DESC LIMIT 1""", (agent_id, moment)).fetchone()
    return Decimal(json.loads(row[0])["equity"]) if row else None


def closed_trades(lab, agent_id):
    """Result per contract of each closed prediction position: bought, then sold or settled."""
    open_positions, results = {}, []
    for kind, raw in lab.db.execute("""SELECT kind, data FROM records WHERE agent_id=? AND kind IN ('fill','settlement')
                                       ORDER BY id""", (agent_id,)):
        data = json.loads(raw)
        if kind == "fill" and data.get("market") != "prediction":
            continue
        symbol = data["symbol"]
        if kind == "fill" and data["side"] == "buy":
            open_positions[symbol] = (Decimal(data["quantity"]), Decimal(data["gross"]) + Decimal(data["fee"]))
            continue
        if symbol not in open_positions:
            continue
        quantity, basis = open_positions.pop(symbol)
        proceeds = (Decimal(data["payout"]) if kind == "settlement"
                    else Decimal(data["gross"]) - Decimal(data["fee"]))
        if quantity:
            results.append((proceeds - basis) / quantity)
    return results


def trades_needed(edge, spread=REFERENCE_SPREAD):
    """Closed trades needed for an average edge to sit two standard errors from zero."""
    edge = abs(Decimal(edge))
    if not edge:
        return None
    return int(((2 * spread / edge) ** 2).to_integral_value(rounding="ROUND_CEILING"))


def precision(results):
    """Plain summary of how far the agent is from telling skill from luck. Information only."""
    n = len(results)
    reference = "; ".join(f"a {cents}-cent edge per contract, about {trades_needed(Decimal(cents) / 100):,}"
                          for cents in (1, 2, 5))
    text = (f"Precision, for information only; the verdict rules are unchanged. A contract's result swings by "
            f"about 50 cents, so telling an edge from luck takes about this many closed trades: {reference}.")
    plural = "closed trade" if n == 1 else "closed trades"
    info = {"closed_trades": n}
    if n >= MIN_CLOSED_FOR_ESTIMATE:
        mean = sum(results) / n
        variance = sum((r - mean) ** 2 for r in results) / (n - 1)
        spread = variance.sqrt() if variance > 0 else Decimal(0)
        error = spread / Decimal(n).sqrt() if spread else Decimal(0)
        z = mean / error if error else Decimal(0)
        needed = trades_needed(mean, spread) if spread and mean else None
        text += (f" So far {n} {plural}, averaging {mean * 100:+.1f} cents per contract, "
                 f"{abs(z):.1f} standard errors {'above' if mean >= 0 else 'below'} zero.")
        if needed:
            text += f" At this average and spread, about {needed:,} closed trades would be needed to be confident."
        info.update(mean=str(mean), spread=str(spread), z=str(z), needed=needed)
    else:
        text += f" So far {n} {plural}, too few to estimate the agent's own spread."
    return text, info


def find_comparison(agents, source):
    groups = {}
    for a in agents:
        if a["source"] == source and a.get("comparison"):
            groups.setdefault(a["comparison"], []).append(a)
    candidates = [g for g in groups.values()
                  if any(a["strategy"] == "fairvalue" and a["cohort"] == "prediction-informed" for a in g)
                  and any(a["strategy"] == "random" and a["cohort"] == "prediction" for a in g)
                  and any(a["cohort"] == "cash" for a in g)]
    return max(candidates, key=lambda g: min(a["id"] for a in g)) if candidates else None


def verdict(checks, trades):
    """'supported' only if every criterion holds; 'not supported' once there are enough trades to judge."""
    if all(checks):
        return "supported"
    if trades >= MIN_TRADES:
        return "not supported"
    return "not enough data yet"


def judge(lab, source="live", *, recorder_state=None, costs=None):
    costs = costs or load_costs()
    group = find_comparison(lab.agents(), source)
    if group is None:
        where = {"live": "live prices", "fixture": "practice data", "replay": "replayed recordings"}[source]
        return {"verdict": None, "text": (
            f"There is no fair-value comparison in {where} to judge yet. Start one with Start Comparison, "
            "Shift-Command-N, and keep the Fair value strategy.")}
    fv = next(a for a in group if a["strategy"] == "fairvalue" and a["cohort"] == "prediction-informed")
    control = next(a for a in group if a["strategy"] == "random" and a["cohort"] == "prediction")
    cash = next(a for a in group if a["cohort"] == "cash")
    observations = fv["frames"]
    hours = _hours(fv["first_frame"], fv["last_frame"])
    cpu, measured = measured_cpu_seconds(recorder_state) if recorder_state else (FALLBACK_CPU_SECONDS, 0)
    power = electricity(observations, hours, costs, cpu)
    bill = power["total"]

    def net(agent):
        return Decimal(agent["equity"]) - bill if agent["cohort"] != "cash" else Decimal(agent["equity"])

    over_cash = net(fv) - net(cash)
    over_control = Decimal(fv["equity"]) - Decimal(control["equity"])  # both pay the same electricity
    trades = fv["fills"]
    halves = None
    if fv["first_frame"] and fv["last_frame"] and fv["first_frame"] != fv["last_frame"]:
        from datetime import datetime, timedelta
        start = datetime.fromisoformat(fv["first_frame"].replace("Z", "+00:00"))
        middle = (start + timedelta(hours=float(hours) / 2)).isoformat().replace("+00:00", "Z")
        fv_mid, cash_mid = _equity_at(lab, fv["id"], middle), _equity_at(lab, cash["id"], middle)
        if fv_mid is not None and cash_mid is not None:
            first = (fv_mid - cash_mid) - bill / 2
            second = over_cash - first
            halves = (first, second)
    checks = [over_cash > 0, over_control > 0, trades >= MIN_TRADES,
              halves is not None and halves[0] > 0 and halves[1] > 0]
    result = verdict(checks, trades)

    days = hours / 24
    span = f"{days:.1f} days" if days >= 1 else f"{hours:.1f} hours"
    lines = []
    if source == "fixture":
        lines.append("Practice data: this is a demonstration of the judge, not evidence about real markets.")
    lines.append(f"Experiment judge, using the rules written down before the experiment began. "
                 f"Collection so far: {span} and {observations:,} observations.")
    lines.append({"supported": "Verdict: supported. All four rules are met. This justifies a longer, repeated "
                               "run. It does not justify real money.",
                  "not supported": "Verdict: not supported. The agent has made enough trades to judge, and at "
                                   "least one rule is not met. This is a useful negative result and is kept.",
                  "not enough data yet": "Verdict: not enough data yet. Keep the recorder running."}[result])
    yes = lambda ok: "yes" if ok else "no"
    lines.append(f"Rule 1, beat holding cash after all costs including electricity: {yes(checks[0])}, "
                 f"{_money(abs(over_cash))} {'ahead' if over_cash >= 0 else 'behind'}.")
    lines.append(f"Rule 2, beat the coin-flip control: {yes(checks[1])}, "
                 f"{_money(abs(over_control))} {'ahead' if over_control >= 0 else 'behind'}.")
    lines.append(f"Rule 3, at least {MIN_TRADES} trades: "
                 + (f"yes, {trades}." if checks[2] else f"not yet, {trades} of {MIN_TRADES}."))
    if halves is None:
        lines.append("Rule 4, beat cash in both halves of the collection: not enough observations to split yet.")
    else:
        lines.append(f"Rule 4, beat cash in both halves of the collection: {yes(checks[3])}. "
                     f"First half: {_versus(halves[0])}. Second half: {_versus(halves[1])}.")
    basis = (f"{cpu:.2f} seconds of computer time per observation, measured over {measured:,} recordings"
             if measured else f"an assumed {cpu:.1f} second of computer time per observation, until the "
                              "background recorder has measured some")
    lines.append(f"Electricity: about {_money(bill)} so far, {power['kwh']:.4f} kilowatt-hours. "
                 f"That is {basis}, at {Decimal(costs['busy_watts']):g} watts and "
                 f"${Decimal(costs['price_per_kwh']):g} per kilowatt-hour"
                 + (f", plus {_money(power['awake'])} for keeping the Mac awake." if power["awake"] else ".")
                 + " Each agent is charged the full amount, as if it ran alone.")
    gross = Decimal(fv["pnl"])
    lines.append(f"Compared with a crypto miner: the fair-value prediction agent's pretend result is "
                 f"{_money(gross, True)} before electricity and {_money(gross - bill, True)} after it. "
                 + ("It earned more than it cost to run." if gross - bill > 0
                    else "It did not earn more than it cost to run."))
    precision_text, precision_info = precision(closed_trades(lab, fv["id"]))
    lines.append(precision_text)
    from finance_lab import shadow
    check = shadow.report(lab, source, [fv["id"]])
    if check["orders"]:
        gap = Decimal(check["gap_total"])
        lines.append(f"Shadow check of this agent's {check['orders']} "
                     f"{'trade' if check['orders'] == 1 else 'trades'}: paper prices were "
                     + (f"worse than the prices it saw by {_money(gap)}, so its paper result is probably pessimistic."
                        if gap > 0 else
                        f"better than the prices it saw by {_money(gap)}, so a real result could be worse by about that."
                        if gap < 0 else "the same as the prices it saw.")
                     + " Use Shadow Order Check for details.")
    others = [a for a in group if a["strategy"] == "fairvalue" and a is not fv]
    if others:
        lines.append("Other fair-value agents, for information only: " + " ".join(
            f"{a['name']}: {_money(net(a) - net(cash), True)} compared with cash after electricity, "
            f"{a['fills']} trades." for a in others))
    rounded = lambda v: str(Decimal(v).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
    return {"verdict": result, "checks": checks, "trades": trades, "observations": observations,
            "over_cash": rounded(over_cash), "over_control": rounded(over_control),
            "halves": [rounded(h) for h in halves] if halves else None,
            "electricity": rounded(bill), "kwh": str(power["kwh"]), "cpu_seconds": str(cpu),
            "precision": precision_info,
            "text": "\n".join(lines)}
