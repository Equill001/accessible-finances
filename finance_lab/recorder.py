"""Background recorder: one live observation per run, scheduled by a macOS launch agent.

The launch agent calls ``lab.py recorder run-once`` every interval. Each run:

1. stops quietly if the owner paused the recorder (a pause file exists);
2. refuses to write when free disk space is low;
3. takes an exclusive lock so two runs never interleave frames;
4. records one live frame (or records nothing, with a reason, on any problem);
5. writes a status file and appends one line to a size-limited log.

Nothing here can place an order. Installing the agent is an explicit owner action that
names both public feeds; the agent copies the engine into its own folder so it keeps
working if the project folder moves and never needs access to protected folders.
"""
import fcntl
import json
import os
import plistlib
import resource
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

LABEL = "org.accessible-finances.recorder"
HOME = Path.home()
STATE = HOME / "Library/Application Support/Accessible Finances/Recorder"
AGENTS = HOME / "Library/LaunchAgents"
MIN_FREE_BYTES = 500 * 1024 * 1024
MAX_LOG_BYTES = 5 * 1024 * 1024
MIN_INTERVAL, MAX_INTERVAL = 60, 3600


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _write_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def read_status(state=STATE):
    try:
        return json.loads((Path(state) / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _log(state, entry):
    log = state / "log.jsonl"
    if log.exists() and log.stat().st_size > MAX_LOG_BYTES:
        os.replace(log, state / "log.1.jsonl")  # keep one older log; never grow without bound
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def is_paused(state=STATE):
    return (Path(state) / "paused").exists()


def pause(state=STATE, reason="Paused by the owner."):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    (state / "paused").write_text(f"{_now()} {reason}\n", encoding="utf-8")


def resume(state=STATE):
    try:
        (Path(state) / "paused").unlink()
    except FileNotFoundError:
        pass


def record_once(database, state=STATE, *, record=None, disk_free=None, notifier=None):
    """Run one scheduled attempt. Returns the status dictionary that was saved.

    ``record(database)`` performs the observation and returns a message; it defaults to a
    live tick with both public feeds. ``disk_free(path)`` returns free bytes. Both are
    injectable so tests never touch the network or the real disk limits. ``notifier(message)``
    posts notifications about problems and the daily briefing; without it none are sent.
    """
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    previous = read_status(state)
    status = {**previous, "database": str(database), "last_attempt": _now()}
    if is_paused(state):
        status.update(outcome="paused", message="Recorder is paused. Nothing was recorded.")
        _write_json(state / "status.json", status)
        return status
    free = (disk_free or (lambda p: shutil.disk_usage(p).free))(Path(database).parent)
    if free < MIN_FREE_BYTES:
        outcome, message = "skipped", (f"Less than 500 MB of disk space is free ({free // (1024 * 1024)} MB). "
                                       "Nothing was recorded. Free some space; recording resumes by itself.")
    else:
        with (state / "run.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                outcome, message = "skipped", "The previous recording was still running. Nothing was recorded."
            else:
                try:
                    message = (record or _live_record)(database)
                    outcome = "recorded"
                except Exception as exc:  # recorded and reported; the next run tries again
                    outcome, message = "failed", str(exc) or exc.__class__.__name__
    failures = 0 if outcome == "recorded" else int(previous.get("consecutive_failures", 0)) + (outcome == "failed")
    status.update(outcome=outcome, message=message, consecutive_failures=failures)
    if outcome == "recorded":
        status["last_success"] = status["last_attempt"]
        status["recorded"] = int(previous.get("recorded", 0)) + 1
    if notifier is not None:
        _notify(database, state, status, previous, notifier)
    usage = resource.getrusage(resource.RUSAGE_SELF)  # this whole pass: start-up, network wait excluded
    status["cpu_seconds"] = round(usage.ru_utime + usage.ru_stime, 3)
    _write_json(state / "status.json", status)
    _log(state, {"time": status["last_attempt"], "outcome": outcome, "message": message,
                 "cpu_seconds": status["cpu_seconds"]})
    return status


def _notify(database, state, status, previous, notifier):
    from finance_lab import briefing
    lab = None
    try:
        if Path(database).exists():
            from finance_lab.engine import Lab
            lab = Lab(str(database))
        briefing.after_run(state, status, previous, lab, describe(state=state), notifier=notifier,
                           reminder=_benefits_reminder())
    except Exception:  # noqa: BLE001 - a notification problem must never stop recording
        pass
    finally:
        if lab is not None:
            lab.close()


def _benefits_reminder():
    """The household benefits reminder due today, if the owner has set up a benefits profile."""
    from datetime import date
    from finance_lab import household
    path = Path(os.environ.get("ACCESSIBLE_FINANCES_HOUSEHOLD", household.DEFAULT_PATH))
    if not path.exists():
        return None
    home = household.Household(path)
    try:
        return household.monthly_reminder(home.profile(), date.today())
    finally:
        home.close()


def _live_record(database):
    from finance_lab.engine import Lab
    from finance_lab.markets import live_frame

    lab = Lab(str(database))
    try:
        frame = live_frame(True, True, settle=lab.open_symbols("live"))
        return "Recorded one live observation." if lab.step(frame) else "This observation was already recorded."
    finally:
        lab.close()


# --- Launch agent management ------------------------------------------------------

def plist_for(database, interval, engine, state=STATE):
    if not MIN_INTERVAL <= int(interval) <= MAX_INTERVAL:
        raise ValueError("Choose an interval from 60 to 3,600 seconds.")
    return {
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/python3", "-I", "-B", str(Path(engine) / "lab.py"),
                             "--database", str(database), "recorder", "run-once"],
        "StartInterval": int(interval),
        "RunAtLoad": True,
        "ProcessType": "Background",
        "LowPriorityIO": True,
        "Nice": 10,
        "StandardOutPath": str(Path(state) / "agent-output.log"),
        "StandardErrorPath": str(Path(state) / "agent-output.log"),
    }


def _launchctl(*args):
    return subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True)


def install(database, interval=60, *, source, state=STATE, agents=AGENTS, launchctl=_launchctl):
    """Copy the engine, write the launch agent, and load it for this user."""
    database = Path(database).expanduser().resolve()
    if any(part in ("Documents", "Desktop", "Downloads") for part in database.parts):
        raise ValueError("Keep the experiment in Application Support. macOS blocks background jobs from "
                         "Documents, Desktop and Downloads without extra permission.")
    state, agents = Path(state), Path(agents)
    engine = state / "engine"
    settings = plist_for(database, interval, engine, state)  # validate before changing anything
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    if engine.exists():
        shutil.rmtree(engine)
    shutil.copytree(Path(source) / "finance_lab", engine / "finance_lab",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(Path(source) / "lab.py", engine / "lab.py")
    agents.mkdir(parents=True, exist_ok=True)
    target = agents / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    if target.exists():
        launchctl("bootout", f"{domain}/{LABEL}")
    temporary = target.with_suffix(".tmp")
    with temporary.open("wb") as handle:
        plistlib.dump(settings, handle)
    os.replace(temporary, target)
    resume(state)
    result = launchctl("bootstrap", domain, str(target))
    if result.returncode != 0:
        raise RuntimeError("macOS did not start the recorder. " + (result.stderr or result.stdout).strip())
    return (f"Background recorder installed. It records live prices every {int(interval)} seconds "
            f"into {database.stem} while you are signed in, even with the app closed.")


def uninstall(*, state=STATE, agents=AGENTS, launchctl=_launchctl):
    target = Path(agents) / f"{LABEL}.plist"
    if not target.exists():
        return "The background recorder is not installed."
    launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
    target.unlink()
    return "Background recorder removed. Recorded observations are kept."


def _stalled(status, interval, now=None):
    """True when the last attempt is older than three intervals (at least ten minutes)."""
    try:
        last = datetime.fromisoformat(status["last_attempt"].replace("Z", "+00:00"))
        allowed = max(600, 3 * int(interval))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return ((now or datetime.now(timezone.utc)) - last).total_seconds() > allowed


def describe(*, state=STATE, agents=AGENTS, now=None):
    target = Path(agents) / f"{LABEL}.plist"
    installed = target.exists()
    settings = {}
    if installed:
        try:
            with target.open("rb") as handle:
                settings = plistlib.load(handle)
        except (OSError, plistlib.InvalidFileException):
            pass
    status = read_status(state)
    paused = is_paused(state)
    args = settings.get("ProgramArguments", [])
    database = args[args.index("--database") + 1] if "--database" in args else status.get("database")
    if not installed:
        summary = "The background recorder is not installed."
    elif paused:
        summary = "The background recorder is installed and paused."
    else:
        summary = f"The background recorder is on, every {settings.get('StartInterval', '?')} seconds."
    lines = [summary]
    if database:
        lines.append(f"Experiment: {Path(database).stem}.")
    if status.get("last_attempt"):
        lines.append(f"Last attempt {status['last_attempt']}: {status.get('message', '')}")
    if status.get("last_success"):
        lines.append(f"Last recorded {status['last_success']}. {status.get('recorded', 0)} observations recorded in total.")
    if status.get("consecutive_failures"):
        lines.append(f"{status['consecutive_failures']} attempts in a row have failed.")
    stalled = installed and not paused and _stalled(status, settings.get("StartInterval"), now)
    if stalled:
        lines.append("Warning: no attempt has run recently. The Mac may have been asleep, or macOS stopped "
                     "the recorder. Turning it off and on again usually fixes this.")
    return {"installed": installed, "paused": paused, "stalled": stalled, "database": database,
            "interval": settings.get("StartInterval"), "status": status, "text": " ".join(lines)}
