#!/usr/bin/env python3
"""Command-line recovery interface and local bridge for the AppKit application."""
import argparse
import csv
from datetime import datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

# The Mac bundle launches this trusted entry point with Python isolated mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from finance_lab import briefing, custom, household, judge, planner, recorder, shadow
from finance_lab.engine import Lab
from finance_lab.markets import fixture_frames, live_frame, replay_frames

BASE = Path.home() / "Library/Application Support/Accessible Finances"
DEFAULT_DB = BASE / "Experiments/First experiment.sqlite3"
GROUPS = {
    "crypto": "Bitcoin trades using Bitcoin information",
    "prediction": "Prediction trades using prediction information",
    "crypto-informed": "Bitcoin trades using both markets",
    "prediction-informed": "Prediction trades using both markets",
    "hybrid": "Trades in both markets using both markets",
    "cash": "Benchmark holding cash",
    "passive": "Benchmark holding Bitcoin",
}
SOURCES = {"fixture": "Synthetic offline demonstration", "live": "Prospective public-feed simulation",
           "replay": "Retrospective replay of recorded quotes"}


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def money(value):
    return f"${Decimal(str(value)):,.2f}"


def percent(value):
    return f"{Decimal(str(value)):.2f}%"


def snapshot(lab, source):
    accounts = [a for a in lab.agents() if a["source"] == source]
    frame = lab.latest_frame(source)
    preview = frame is None and source == "fixture"
    if preview:
        frame = next(iter(fixture_frames()))
    return {"agents": accounts, "source": source, "market": frame, "preview": preview}


def market_text(state):
    frame = state["market"]
    if not frame:
        return "No paired observation has been recorded in this experiment."
    spot, event = frame["spot"], frame["prediction"]
    preview = "Preview of first observation" if state["preview"] else "Last recorded observation"
    return "\n".join([
        SOURCES[state["source"]], f"{preview} at {frame['timestamp']} (UTC).", "",
        f"Bitcoin spot, {spot['symbol']}", f"Bid {money(spot['bid'])} for {spot['bid_size']} BTC.",
        f"Ask {money(spot['ask'])} for {spot['ask_size']} BTC.", f"Observed {spot['observed_at']}.", "",
        f"Prediction market, YES contract. {event['title']}", f"Identifier {event['symbol']}.",
        f"Bid {event['bid']} dollars for {event['bid_size']} contracts.",
        f"Ask {event['ask']} dollars for {event['ask_size']} contracts.",
        f"Observed {event['observed_at']}. Closes {event['closes_at']} (UTC).",
        f"Contract rules. {event['rules']}",
    ])


def account_text(a):
    lines = [
        f"Agent {a['id']}. {a['name']}. {a['status'].capitalize()}.",
        f"{GROUPS[a['cohort']]}. Strategy {a['strategy']}.",
        f"Starting balance {money(a['initial'])}. Cash {money(a['cash'])}. "
        f"Portfolio {money(a['equity'])}.",
        f"Simulated gain or loss {money(a['pnl'])} ({percent(a['return_pct'])}). "
        f"Maximum drawdown {percent(a['drawdown_pct'])}.",
        f"Fees {money(a['fees'])}. Realized {money(a['realized'])}. Unrealized {money(a['unrealized'])}.",
    ]
    positions = a["positions"]
    if positions:
        for p in positions:
            stale = " Last available bid is stale." if p["stale"] else ""
            lines.append(f"Position {p['quantity']} {p['symbol']}. Marked value {money(p['value'])}.{stale}")
    else:
        lines.append("No open positions.")
    if a.get("comparison"):
        lines.append(f"Matched comparison {a['comparison']}.")
    if a.get("first_frame"):
        lines.append(f"Observation window {a['first_frame']} through {a['last_frame']}.")
    return "\n".join(lines)


def duration_text(first, last):
    if not first or not last:
        return "no observations yet"
    minutes = int((instant(last) - instant(first)).total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    return f"{minutes / 60:.1f} hours"


def summary_text(accounts):
    """One plain paragraph per agent: net result, costs, benchmarks, and whether it can be judged yet."""
    paragraphs = []
    for a in accounts:
        if a["cohort"] == "cash":
            continue
        peers = [b for b in accounts if b["comparison"] and b["comparison"] == a["comparison"]]
        pnl = Decimal(a["pnl"])
        costs = Decimal(a["fees"]) + Decimal(a["spread_cost"]) + Decimal(a["slippage_cost"])
        trades = "1 trade" if a["fills"] == 1 else f"{a['fills']} trades"
        if pnl:
            result = (f"{'gained' if pnl > 0 else 'lost'} {money(abs(pnl))} "
                      f"({percent(abs(Decimal(a['return_pct'])))}) after")
        else:
            result = "broke even after"
        text = (f"{a['name']} {result} {money(costs)} in fees and price gaps, "
                f"over {duration_text(a['first_frame'], a['last_frame'])} and {trades}.")
        cash = next((b for b in peers if b["cohort"] == "cash"), None)
        if cash and a is not cash:
            gap = Decimal(a["equity"]) - Decimal(cash["equity"])
            text += (f" That is {money(abs(gap))} {'more' if gap > 0 else 'less'} than holding cash." if gap
                     else " That is the same as holding cash.")
        if a["strategy"] not in ("cash", "passive", "random"):
            market = "spot" if a["cohort"] in ("crypto", "crypto-informed") else "prediction"
            control = next((b for b in peers if b["strategy"] == "random"
                            and (b["cohort"] == "crypto") == (market == "spot")), None)
            if control:
                gap = Decimal(a["equity"]) - Decimal(control["equity"])
                text += f" The random no-skill control in the same market {'did worse' if gap > 0 else 'did better' if gap < 0 else 'did the same'}."
            if a["fills"] < 30:
                text += " Too few trades to tell skill from luck. About 30 or more are needed."
        paragraphs.append(text)
    if not paragraphs:
        return ""
    return "Summary. Simulated money only.\n" + "\n".join(paragraphs)


def render_status(lab, source):
    data = snapshot(lab, source)
    data["market_text"] = market_text(data)
    details = "\n\n".join(account_text(a) for a in data["agents"])
    summary = summary_text(data["agents"])
    data["summary_text"] = summary
    data["report_text"] = ("\n\n".join(part for part in (summary, details) if part) or
                           "No simulated agents in this source. Create one agent or start a matched comparison.")
    return data


def remaining_fixture(lab):
    last = lab.last_time("fixture")
    return [f for f in fixture_frames() if last is None or instant(f["timestamp"]) > instant(last)]


def tick(lab, args):
    count = getattr(args, "count", 1)
    if not 1 <= count <= 10000:
        raise ValueError("Choose between 1 and 10,000 observations.")
    if args.source == "live":
        if count != 1:
            raise ValueError("Live prices are recorded one observation at a time.")
        frame = live_frame(allow_spot=args.allow_spot, allow_prediction=args.allow_prediction,
                           settle=lab.open_symbols("live"))
        advanced = lab.step(frame)
        return {"message": "Recorded one live observation." if advanced else "This observation was already recorded.",
                "complete": False}
    pending = remaining_fixture(lab)
    if not pending:
        return {"message": "Practice series complete. Review or export these results. Choose New Experiment to repeat.",
                "complete": True}
    for frame in pending[:count]:
        lab.step(frame)
    done, left = min(count, len(pending)), len(pending) - min(count, len(pending))
    noun = "observation" if done == 1 else "observations"
    return {"message": f"Recorded {done} practice {noun}. {left} remain.", "complete": False, "remaining": left}


def parse_args():
    parser = argparse.ArgumentParser(description="Accessible Finances, a local simulation-only trading laboratory.")
    parser.add_argument("--database", type=Path, default=DEFAULT_DB, help="SQLite experiment file")
    parser.add_argument("--json", action="store_true", help="structured output for automation")
    parser.add_argument("--recorder-state", type=Path, default=recorder.STATE, help=argparse.SUPPRESS)
    parser.add_argument("--costs", type=Path, help=argparse.SUPPRESS,
                        default=Path(os.environ.get("ACCESSIBLE_FINANCES_COSTS", judge.COSTS_FILE)))
    parser.add_argument("--household", type=Path, help="household (budget and benefits) database",
                        default=Path(os.environ.get("ACCESSIBLE_FINANCES_HOUSEHOLD", household.DEFAULT_PATH)))
    parser.add_argument("--core-state", type=Path, help=argparse.SUPPRESS,
                        default=Path(os.environ.get("ACCESSIBLE_FINANCES_CORE_STATE", BASE)))
    parser.add_argument("--planner-db", type=Path, help=argparse.SUPPRESS,
                        default=Path(os.environ["ACCESSIBLE_FINANCES_PLANNER_DB"])
                        if os.environ.get("ACCESSIBLE_FINANCES_PLANNER_DB") else None)
    parser.add_argument("--app-id", choices=["accessible-finances", "accessible-budget"],
                        default=os.environ.get("ACCESSIBLE_FINANCES_APP_ID", "accessible-finances"),
                        help=argparse.SUPPRESS)
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "create", "compare", "tick"):
        cmd = subs.add_parser(name, help={
            "status": "show agents and latest market information", "create": "create one paused agent",
            "compare": "start five matched groups and two benchmarks", "tick": "record the next observation",
        }[name])
        choices = list(SOURCES) if name == "status" else ["fixture", "live"]
        cmd.add_argument("--source", choices=choices, default="fixture")
        if name in ("create", "compare"):
            cmd.add_argument("--capital", default="25", help="simulated starting dollars per agent")
        if name == "compare":
            cmd.add_argument("--strategy", choices=["momentum", "fairvalue"], default="momentum",
                             help="momentum: seven groups; fairvalue: cross-market agents, random controls, benchmarks")
        if name == "create":
            cmd.add_argument("--name", required=True)
            cmd.add_argument("--cohort", choices=GROUPS, default="crypto")
            cmd.add_argument("--max-loss-pct", default="100", help="pause after losing this percent of the start")
            cmd.add_argument("--start", action="store_true", help="start the agent immediately")
        if name == "tick":
            cmd.add_argument("--allow-spot", action="store_true", help="authorize spot feed and local recording")
            cmd.add_argument("--allow-prediction", action="store_true", help="authorize event feed and local recording")
            cmd.add_argument("--count", type=int, default=1, help="practice observations to record (practice data only)")
    control = subs.add_parser("control", help="start, pause or terminate one agent")
    control.add_argument("id", type=int)
    control.add_argument("state", choices=["running", "paused", "terminated"])
    subs.add_parser("pause-all", help="pause running agents in every source")
    records = subs.add_parser("records", help="inspect decisions, fills and valuations")
    records.add_argument("--agent", type=int)
    records.add_argument("--limit", type=int, default=100)
    export = subs.add_parser("export", help="export all agents and underlying evidence")
    export.add_argument("directory", type=Path)
    replay = subs.add_parser("replay", help="run a retrospective comparison on an authorized local recording in a new experiment")
    replay.add_argument("file", type=Path)
    replay.add_argument("--capital", default="25")
    replay.add_argument("--strategy", choices=["momentum", "fairvalue"], default="momentum",
                        help="fairvalue re-runs experiment E1 on the recording")
    rec = subs.add_parser("recorder", help="background recorder of live prices (macOS launch agent)")
    rec.add_argument("action", choices=["status", "install", "uninstall", "pause", "resume", "run-once",
                                        "notify-on", "notify-off"])
    rec.add_argument("--hour", type=int, help="local hour for the daily briefing notification, 0 to 23")
    rec.add_argument("--interval", type=int, default=60, help="seconds between recordings, 60 to 3600")
    rec.add_argument("--allow-spot", action="store_true", help="authorize the Coinbase public feed")
    rec.add_argument("--allow-prediction", action="store_true", help="authorize the Kalshi public feed")
    subs.add_parser("briefing", help="plain spoken summary of the recorder and live agents")
    verdict = subs.add_parser("judge", help="judge the fair-value experiment against its registered rules")
    verdict.add_argument("--source", choices=list(SOURCES), default="live")
    shade = subs.add_parser("shadow", help="rebuild the orders a real bot would have sent and check paper fills")
    shade.add_argument("--source", choices=list(SOURCES), default="live")
    costs = subs.add_parser("costs", help="electricity price and power used for running-cost estimates")
    costs.add_argument("--price-per-kwh", help="dollars per kilowatt-hour, from your electricity bill")
    costs.add_argument("--busy-watts", help="extra watts while the lab computes (default 10)")
    costs.add_argument("--awake-watts", help="watts for keeping the Mac awake only for the lab (default 0)")
    plan = subs.add_parser("planner", help="plain-language conversation that sets up one agent with informed consent")
    plan.add_argument("action", choices=["start", "say", "accept", "show"])
    plan.add_argument("--id", type=int, help="conversation number from planner start")
    plan.add_argument("--text", default="", help="what you say, or the confirmation 'I understand'")
    plan.add_argument("--ai", choices=["auto", "off"], default=os.environ.get("ACCESSIBLE_FINANCES_PLANNER_AI", "auto"),
                      help="auto: use a local Ollama model on this Mac if one is running")
    home = subs.add_parser("household", help="bank statement import, monthly summary, budgets and benefits check")
    home.add_argument("action", choices=["summary", "import", "benefits", "reminder", "profile", "rule", "budget"])
    home.add_argument("--date", help=argparse.SUPPRESS)  # YYYY-MM-DD, for checking reminders on another day
    home.add_argument("--file", type=Path, help="CSV statement exported from your bank")
    home.add_argument("--account", default="Checking")
    home.add_argument("--spending-positive", action="store_true", help="statement shows spending as positive numbers")
    home.add_argument("--month", help="YYYY-MM; default is the latest month")
    home.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                      help="profile: ssi, ssdi, medicaid, able, couple, blind (yes/no); countable_resources, "
                           "able_balance, monthly_work_earnings (dollars)")
    home.add_argument("--pattern", help="rule: text to match in descriptions")
    home.add_argument("--category", help="rule or budget category")
    home.add_argument("--amount", help="budget: monthly dollars (0 removes it)")
    words = subs.add_parser("strategy", help="describe a strategy in your own words: read it back, test it, start it")
    words.add_argument("action", choices=["read", "test", "start"])
    words.add_argument("--text", required=True, help="the strategy in your own words")
    words.add_argument("--risk", choices=list(planner.RISK), default="careful")
    words.add_argument("--capital", default="25")
    words.add_argument("--name", default="")
    words.add_argument("--consent", default="", help='start: the words "I understand"')
    words.add_argument("--ai", choices=["auto", "off"], default=os.environ.get("ACCESSIBLE_FINANCES_PLANNER_AI", "auto"))
    core = subs.add_parser("core", help="optional local Accessibility Core: discover, connect or disconnect")
    core.add_argument("action", nargs="?", default="discover", choices=["discover", "connect", "disconnect", "status"],
                      help="connect reads {\"token\": ...} as JSON on standard input")
    core.add_argument("--socket", type=Path)
    return parser.parse_args()


def perform(lab, args):
    if args.command == "status":
        return render_status(lab, args.source)
    if args.command == "create":
        name = args.name.strip()
        if not name or len(name) > 100 or not name.isprintable():
            raise ValueError("Use a printable agent name between 1 and 100 characters.")
        agent = lab.create(name, args.cohort, args.capital, source=args.source, max_loss_pct=args.max_loss_pct)
        if args.start:
            lab.set_status(agent, "running")
            return {"message": f"Created and started agent {agent}, {name}.", "id": agent}
        return {"message": f"Created paused agent {agent}, {name}.", "id": agent}
    if args.command == "compare":
        ids = lab.create_comparison(args.capital, source=args.source, strategy=args.strategy)
        return {"message": f"Started {len(ids)} matched simulated agents.", "ids": ids}
    if args.command == "control":
        lab.set_status(args.id, args.state)
        return {"message": f"Agent {args.id} is {args.state}."}
    if args.command == "pause-all":
        count = lab.pause_all()
        recorder.pause(args.recorder_state, "Paused by Pause All.")
        note = " Background recorder paused." if recorder.describe(state=args.recorder_state)["installed"] else ""
        return {"message": f"Paused {count} running agents in this experiment.{note}"}
    if args.command == "tick":
        return tick(lab, args)
    if args.command == "judge":
        return judge.judge(lab, args.source, recorder_state=args.recorder_state, costs=judge.load_costs(args.costs))
    if args.command == "shadow":
        return shadow.report(lab, args.source)
    if args.command == "briefing":
        info = recorder.describe(state=args.recorder_state)
        text = briefing.briefing_text(lab.agents(), info, args.recorder_state)
        if Path(args.household).exists():
            home = household.Household(args.household)
            try:
                due = household.monthly_reminder(home.profile(), __import__("datetime").date.today())
            finally:
                home.close()
            if due:
                text += "\n" + due["text"]
        return {"text": text}
    if args.command == "records":
        if not 1 <= args.limit <= 10000:
            raise ValueError("Choose a record limit between 1 and 10,000.")
        rows = lab.records(agent_id=args.agent, limit=args.limit)
        lines = [f"{r['timestamp']} · Agent {r['agent_id']} · {r['kind']}. {r['detail']}\n"
                 + json.dumps(r["data"], ensure_ascii=False, sort_keys=True) for r in rows]
        return {"records": rows, "text": "\n\n".join(lines) or "No records in this selection."}
    if args.command == "export":
        files = lab.export(args.directory)
        return {"message": f"Exported {len(files)} files to {args.directory}.", "files": [str(f) for f in files]}
    if args.command == "replay":
        frames = list(replay_frames(args.file))
        if not frames:
            raise ValueError("Recording contains no observations.")
        lab.create_comparison(args.capital, source="replay", strategy=args.strategy)
        for frame in frames:
            lab.step(frame)
        return render_status(lab, "replay")
    raise ValueError("Unknown command.")


def run_recorder(args):
    state = args.recorder_state
    if args.action == "run-once":
        return recorder.record_once(args.database, state, notifier=briefing.notify)
    if args.action in ("notify-on", "notify-off"):
        message = briefing.save_settings(state, args.action == "notify-on", args.hour)
        return {"message": message, **briefing.settings(state)}
    if args.action == "install":
        if not (args.allow_spot and args.allow_prediction):
            raise ValueError("The recorder contacts both public feeds. Authorize them with "
                             "--allow-spot and --allow-prediction. No account or key is used.")
        message = recorder.install(args.database, args.interval, source=Path(__file__).resolve().parent, state=state)
        return {"message": message, **recorder.describe(state=state)}
    if args.action == "uninstall":
        return {"message": recorder.uninstall(state=state), **recorder.describe(state=state)}
    if args.action == "pause":
        recorder.pause(state)
        return {"message": "Background recorder paused.", **recorder.describe(state=state)}
    if args.action == "resume":
        recorder.resume(state)
        return {"message": "Background recorder resumed.", **recorder.describe(state=state)}
    info = recorder.describe(state=state)
    return {"message": info["text"], **info, "notifications": briefing.settings(state)}


def run_planner(args):
    planner_db = args.planner_db or (Path(args.database).parent / "planner.sqlite3")
    store = planner.PlannerStore(planner_db)
    try:
        ai = planner.LocalAI() if args.ai == "auto" else None
        if args.action == "start":
            profile = household.read_profile_readonly(args.household)
            return planner.start(store, args.ai, ai, profile=profile)
        if args.id is None:
            raise ValueError("Give the conversation number with --id.")
        if args.action == "show":
            state = planner.load(store, args.id)
            text = "\n\n".join(("You: " if t["who"] == "you" else "Planner: ") + t["text"] for t in state["transcript"])
            return {"id": args.id, "step": state["step"], "ready": state["step"] == "review", "text": text,
                    "agent": state.get("agent")}
        lab = Lab(str(args.database))
        try:
            if args.action == "accept":
                return planner.accept(store, lab, args.id, args.text)
            return planner.say(store, args.id, args.text, ai, lab)
        finally:
            lab.close()
    finally:
        store.close()


PROFILE_YES = {"yes": True, "y": True, "true": True, "on": True, "no": False, "n": False, "false": False, "off": False}


def run_strategy(args):
    ai = planner.LocalAI() if args.ai == "auto" else None
    reading = custom.understand(args.text, ai)
    if args.action == "read" or not reading["ready"]:
        return reading
    loss, exposure = planner.RISK[args.risk]
    if args.action == "test":
        return {**custom.test_strategy(reading["spec"], args.database, capital=args.capital,
                                       exposure_pct=exposure, max_loss_pct=loss), "spec": reading["spec"]}
    args.database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lab = Lab(str(args.database))
    try:
        return custom.start_strategy(lab, reading["spec"], name=args.name, consent=args.consent,
                                     capital=args.capital, exposure_pct=exposure, max_loss_pct=loss)
    finally:
        lab.close()


def run_household(args):
    home = household.Household(args.household)
    try:
        if args.action == "import":
            if not args.file:
                raise ValueError("Choose a CSV statement with --file.")
            return home.import_csv(args.file, args.account, args.spending_positive)
        if args.action == "reminder":
            from datetime import date
            return home.reminder(date.fromisoformat(args.date) if args.date else None)
        if args.action == "benefits":
            return {"text": home.benefits_text(), "profile": home.profile(), "rules_year": household.RULES["year"]}
        if args.action == "profile":
            changes = {}
            for item in args.set:
                key, _, value = item.partition("=")
                key = key.strip().lower()
                if key in household.PROFILE_FLAGS:
                    if value.strip().lower() not in PROFILE_YES:
                        raise ValueError(f"Use yes or no for {key}.")
                    changes[key] = PROFILE_YES[value.strip().lower()]
                else:
                    changes[key] = value.strip()
            message = home.set_profile(**changes) if changes else "No changes."
            return {"message": message, "profile": home.profile(), "text": home.benefits_text()}
        if args.action == "rule":
            if not (args.pattern and args.category):
                raise ValueError("Give --pattern and --category.")
            return {"message": home.add_rule(args.pattern, args.category)}
        if args.action == "budget":
            if not (args.category and args.amount is not None):
                raise ValueError("Give --category and --amount.")
            return {"message": home.set_budget(args.category, args.amount)}
        return home.summary(args.month)
    finally:
        home.close()


def run_core(args):
    from finance_lab import core
    if args.action == "connect":
        data = json.loads(sys.stdin.read(4096) or "{}")
        return core.connect(data.get("token") if isinstance(data, dict) else None,
                            args.core_state, args.socket, app_id=args.app_id)
    if args.action == "disconnect":
        return core.disconnect(args.core_state)
    result = core.discover(args.socket)
    result.update({"activity": core.connection(args.core_state, app_id=args.app_id, socket_path=args.socket)})
    return result


def report_to_core(args, started, error=None):
    """Tell Core (if connected) which command ran and how it ended. Never amounts or names."""
    if args.command == "core":
        return
    from finance_lab import core
    name = args.command + (f"-{args.action}" if args.command in ("recorder", "planner", "household", "strategy")
                           else "")
    core.report(name, "failed" if error else "finished", (time.monotonic() - started) * 1000,
                cause=type(error).__name__.lower() if error else "-", state=args.core_state,
                socket_path=getattr(args, "socket", None), app_id=args.app_id)


def main():
    args = parse_args()
    os.umask(0o077)
    started = time.monotonic()
    try:
        if args.command == "core":
            result = run_core(args)
        elif args.command == "recorder":
            result = run_recorder(args)
        elif args.command == "costs":
            changes = {"price_per_kwh": args.price_per_kwh, "busy_watts": args.busy_watts,
                       "awake_watts": args.awake_watts}
            if any(v is not None for v in changes.values()):
                text = judge.save_costs(args.costs, **changes)
            else:
                text = judge.costs_text(judge.load_costs(args.costs))
            result = {"text": text, **judge.load_costs(args.costs)}
        elif args.command == "planner":
            result = run_planner(args)
        elif args.command == "household":
            result = run_household(args)
        elif args.command == "strategy":
            result = run_strategy(args)
        else:
            args.database.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if args.command == "replay":
                # Reserve exclusively so a concurrent process cannot replace an existing run.
                with args.database.open("xb"):
                    pass
            lab = Lab(str(args.database))
            try:
                result = perform(lab, args)
            finally:
                lab.close()
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        elif "report_text" in result:
            print(result["market_text"] + "\n\n" + result["report_text"])
        else:
            print(result.get("text") or result.get("reply") or result.get("message") or json.dumps(result, indent=2))
        report_to_core(args, started)
        return 0
    except (ValueError, OSError, RuntimeError, ArithmeticError, sqlite3.Error, KeyError) as exc:
        report_to_core(args, started, exc)
        msg = str(exc)
        print(json.dumps({"error": msg}) if args.json else msg, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
