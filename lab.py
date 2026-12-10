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

# The Mac bundle launches this trusted entry point with Python isolated mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from finance_lab import recorder
from finance_lab.evaluate import CONTROL_COHORT, DEFAULT_CONTROLS, evaluate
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
            # Same pairing as the evaluation: a random control that trades the same markets.
            control_cohort = CONTROL_COHORT.get(a["cohort"])
            control = next((b for b in peers if b["strategy"] == "random"
                            and b["cohort"] == control_cohort), None)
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
    replay.add_argument("--strategy", choices=["momentum", "fairvalue"], default="fairvalue",
                        help="comparison to replay; fairvalue matches experiment E1")
    evaluation = subs.add_parser("evaluate", help="check a comparison against the pre-registered criteria")
    evaluation.add_argument("--source", choices=list(SOURCES), default="live")
    evaluation.add_argument("--comparison", help="comparison identifier; default is the most recent")
    evaluation.add_argument("--controls", type=int, default=DEFAULT_CONTROLS,
                            help="random no-skill runs on the same prices, 0 to 200")
    rec = subs.add_parser("recorder", help="background recorder of live prices (macOS launch agent)")
    rec.add_argument("action", choices=["status", "install", "uninstall", "pause", "resume", "run-once"])
    rec.add_argument("--interval", type=int, default=60, help="seconds between recordings, 60 to 3600")
    rec.add_argument("--allow-spot", action="store_true", help="authorize the Coinbase public feed")
    rec.add_argument("--allow-prediction", action="store_true", help="authorize the Kalshi public feed")
    core = subs.add_parser("core", help="discover optional local Accessibility Core capabilities")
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
    if args.command == "records":
        if not 1 <= args.limit <= 10000:
            raise ValueError("Choose a record limit between 1 and 10,000.")
        rows = lab.records(agent_id=args.agent, limit=args.limit)
        lines = [f"{r['timestamp']} · Agent {r['agent_id']} · {r['kind']}. {r['detail']}\n"
                 + json.dumps(r["data"], ensure_ascii=False, sort_keys=True) for r in rows]
        return {"records": rows, "text": "\n\n".join(lines) or "No records in this selection."}
    if args.command == "evaluate":
        return evaluate(lab, args.source, args.comparison, args.controls)
    if args.command == "export":
        files = lab.export(args.directory)
        # A plain-language check of each comparison against the pre-registered criteria, so the
        # app's Export Results gives the evaluation without any Terminal use.
        path = Path(args.directory) / "evaluation.txt"
        with path.open("x", encoding="utf-8") as handle:
            sections = [evaluate(lab, source, controls=10)["text"] for source in SOURCES
                        if any(a["source"] == source and a["comparison"] for a in lab.agents())]
            handle.write("Accessible Finances — evaluation against pre-registered criteria\n\n"
                         + ("\n\n".join(sections) or "No matched comparison to evaluate.") + "\n")
        files.append(str(path))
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
        return recorder.record_once(args.database, state)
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
    return {"message": info["text"], **info}


def main():
    args = parse_args()
    os.umask(0o077)
    try:
        if args.command == "core":
            from finance_lab.core import discover
            result = discover(args.socket)
        elif args.command == "recorder":
            result = run_recorder(args)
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
            print(result.get("text") or result.get("message") or json.dumps(result, indent=2))
        return 0
    except (ValueError, OSError, RuntimeError, ArithmeticError, sqlite3.Error, KeyError) as exc:
        msg = str(exc)
        print(json.dumps({"error": msg}) if args.json else msg, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
