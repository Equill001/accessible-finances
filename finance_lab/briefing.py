"""Spoken progress updates: a plain briefing, and macOS notifications about problems.

The background recorder calls ``after_run`` once per pass. It notifies the owner when
recording keeps failing, when it recovers, when an agent reaches its loss limit, and once a
day with a short briefing. Notifications carry no amounts beyond the owner's own pretend
results. They can be turned off.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess

FAILURE_ALERT = 3
DEFAULT_SETTINGS = {"notifications": True, "briefing_hour": 9}


def _money(value):
    value = Decimal(str(value))
    return f"${abs(value):,.2f}"


def _instant(text):
    return datetime.fromisoformat(str(text).replace("Z", "+00:00"))


def settings(state):
    try:
        data = json.loads((Path(state) / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    merged = dict(DEFAULT_SETTINGS)
    if isinstance(data.get("notifications"), bool):
        merged["notifications"] = data["notifications"]
    if isinstance(data.get("briefing_hour"), int) and 0 <= data["briefing_hour"] <= 23:
        merged["briefing_hour"] = data["briefing_hour"]
    return merged


def save_settings(state, notifications=None, briefing_hour=None):
    current = settings(state)
    if notifications is not None:
        current["notifications"] = bool(notifications)
    if briefing_hour is not None:
        if not 0 <= int(briefing_hour) <= 23:
            raise ValueError("Choose a briefing hour from 0 to 23.")
        current["briefing_hour"] = int(briefing_hour)
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = state / "settings.tmp"
    temporary.write_text(json.dumps(current), encoding="utf-8")
    os.replace(temporary, state / "settings.json")
    hour = current["briefing_hour"]
    when = f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"
    return (f"Notifications are on: problems right away, and a daily briefing after {when}."
            if current["notifications"] else "Notifications are off. Briefings are still available in the app.")


def recorder_day(state, now=None):
    """Counts of recorder outcomes over the last 24 hours, from its own log."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    counts = {"recorded": 0, "failed": 0, "skipped": 0, "paused": 0}
    last_problem = None
    for name in ("log.1.jsonl", "log.jsonl"):
        try:
            lines = (Path(state) / name).read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                entry = json.loads(line)
                when = _instant(entry["time"])
            except (ValueError, KeyError, TypeError):
                continue
            if when >= since and entry.get("outcome") in counts:
                counts[entry["outcome"]] += 1
                if entry["outcome"] in ("failed", "skipped"):
                    last_problem = entry.get("message")
    return counts, last_problem


def agent_line(a):
    pnl = Decimal(a["pnl"])
    trades = "1 trade" if a["fills"] == 1 else f"{a['fills']} trades"
    result = (f"up {_money(pnl)}" if pnl > 0 else f"down {_money(pnl)}" if pnl < 0 else "even")
    line = f"{a['name']}: {result} ({Decimal(a['return_pct']):.1f} percent) after {trades}"
    if a["status"] == "paused":
        line += ", paused"
    if a["strategy"] not in ("cash", "passive") and a["fills"] < 30:
        line += ", too few trades to judge"
    return line + "."


def briefing_text(agents, recorder_info, state, now=None):
    now = now or datetime.now(timezone.utc)
    local = now.astimezone()
    parts = [f"Accessible Finances briefing for {local.strftime('%A, %B')} {local.day}. Pretend money only."]
    attention = []
    if recorder_info.get("installed"):
        counts, problem = recorder_day(state, now)
        if recorder_info.get("paused"):
            parts.append("The background recorder is paused.")
            attention.append("Resume the recorder with Command-B when you are ready.")
        else:
            parts.append(f"The background recorder is on. In the last 24 hours it recorded "
                         f"{counts['recorded']:,} observations"
                         + (f", {counts['failed']} attempts failed" if counts["failed"] else "")
                         + (f", {counts['skipped']} were skipped" if counts["skipped"] else "") + ".")
        failures = recorder_info.get("status", {}).get("consecutive_failures", 0)
        if failures >= FAILURE_ALERT:
            attention.append(f"The last {failures} recordings failed. Latest reason: "
                             f"{recorder_info['status'].get('message', 'unknown')}")
        elif problem and counts["failed"]:
            parts.append(f"Last problem: {problem}")
    else:
        parts.append("The background recorder is off, so live prices are recorded only while you press Command-R.")
    live = [a for a in agents if a["source"] == "live" and a["status"] != "terminated"]
    if live:
        parts.append("Live agents. " + " ".join(agent_line(a) for a in live if a["cohort"] != "cash"))
        stopped = [a for a in live if a["status"] == "paused" and a["cohort"] != "cash"]
        if stopped:
            attention.append(f"{len(stopped)} live agent{'s are' if len(stopped) != 1 else ' is'} paused. "
                             "Review them with Command-K.")
    else:
        parts.append("No live agents yet. Start one with the Planner, Command-T, or a comparison, Shift-Command-N.")
    parts.append("Needs your attention: " + " ".join(attention) if attention else "Nothing needs your attention.")
    return "\n".join(parts)


def notify(message, title="Accessible Finances"):
    """Post a macOS notification. Text is passed as arguments, never as script code."""
    script = ["-e", "on run argv", "-e", "display notification (item 1 of argv) with title (item 2 of argv)",
              "-e", "end run"]
    subprocess.run(["/usr/bin/osascript", *script, message[:240], title], capture_output=True, timeout=10)


def after_run(state, status, previous, lab, recorder_info, *, notifier=notify, now=None, reminder=None):
    """Decide which notifications this recorder pass deserves. Returns the messages sent."""
    config = settings(state)
    if not config["notifications"]:
        return []
    sent = []
    failures = int(status.get("consecutive_failures", 0))
    if status.get("outcome") == "failed" and failures == FAILURE_ALERT:
        sent.append(f"Recorder problem: the last {failures} attempts failed. {status.get('message', '')}")
    if status.get("outcome") == "recorded" and int(previous.get("consecutive_failures", 0)) >= FAILURE_ALERT:
        sent.append("The background recorder is working again.")
    seen = int(previous.get("last_alert_record", 0))
    newest = seen
    if lab is not None:
        rows = lab.db.execute("""SELECT records.id, agents.name FROM records JOIN agents ON agents.id=records.agent_id
            WHERE records.kind='lifecycle' AND records.detail LIKE 'Loss threshold%' AND records.id>?
            ORDER BY records.id""", (seen,)).fetchall()
        for row in rows:
            newest = max(newest, row[0])
            if seen:  # the first pass only learns where to start; it does not replay history
                sent.append(f"{row[1]} reached its loss limit and paused itself. Pretend money only.")
        if not seen:
            newest = max(newest, lab.db.execute("SELECT coalesce(max(id), 0) FROM records").fetchone()[0])
    status["last_alert_record"] = newest
    now = now or datetime.now(timezone.utc)
    local = now.astimezone()
    today = local.date().isoformat()
    if local.hour >= config["briefing_hour"] and previous.get("last_briefing") != today and lab is not None:
        text = briefing_text(lab.agents(), recorder_info, state, now)
        try:
            (Path(state) / "briefing.txt").write_text(text + "\n", encoding="utf-8")
        except OSError:
            pass
        lines = text.splitlines()
        sent.append(" ".join(lines[1:3]) if len(lines) > 2 else text)
        status["last_briefing"] = today
    if reminder:
        fresh = [key for key in reminder["keys"] if key not in previous.get("reminders_sent", [])]
        status["reminders_sent"] = (list(previous.get("reminders_sent", [])) + fresh)[-24:]
        if fresh:
            from finance_lab.household import REMINDER_NOTICE
            sent.append(REMINDER_NOTICE)
    elif previous.get("reminders_sent"):
        status["reminders_sent"] = previous["reminders_sent"]
    for message in sent:
        try:
            notifier(message)
        except (OSError, subprocess.SubprocessError):
            pass
    return sent
