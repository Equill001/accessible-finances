"""Optional, read-only discovery for Accessibility Core's local v1 service."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import socket
import stat
import time


def _unavailable(message):
    return {"available": False, "version": None, "capabilities": [],
            "interfaces": [], "message": message}


def _names(values):
    if (not isinstance(values, list) or len(values) > 64
            or any(not isinstance(name, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name) for name in values)):
        raise ValueError("Invalid discovery names.")
    return sorted(set(values))


def discover(socket_path=None):
    """Return safe-to-display discovery metadata. Financial records stay local."""
    path = (Path(socket_path).expanduser() if socket_path is not None
            else Path.home() / ".accessibility-core" / "core.sock")
    try:
        folder = path.parent.lstat()
        endpoint = path.lstat()
        if (not stat.S_ISDIR(folder.st_mode) or not stat.S_ISSOCK(endpoint.st_mode)
                or any(info.st_uid != os.getuid() or info.st_mode & 0o077
                       for info in (folder, endpoint))):
            return _unavailable("Core requires a private, owner-only local socket.")
        limit = 65536
        deadline = time.monotonic() + 1
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(1)
            client.connect(str(path))
            client.sendall(b'{"version":1,"action":"discover"}\n')
            data = bytearray()
            while len(data) <= limit and b"\n" not in data:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                client.settimeout(remaining)
                part = client.recv(min(4096, limit + 1 - len(data)))
                if not part:
                    break
                data.extend(part)
    except (OSError, ValueError):
        return _unavailable("Core is unavailable. The laboratory can run independently.")
    try:
        if len(data) > limit or data.count(b"\n") != 1 or not data.endswith(b"\n"):
            raise ValueError
        reply = json.loads(data.decode("utf-8"))
        if (not isinstance(reply, dict) or type(reply.get("version")) is not int
                or reply["version"] != 1):
            return _unavailable("Core did not return a compatible version 1 discovery response.")
        resources = reply.get("resources")
        if not isinstance(resources, list) or len(resources) > 64:
            raise ValueError
        capabilities = _names([row.get("capability") if isinstance(row, dict) else None
                               for row in resources])
        interfaces = _names(reply.get("interfaces", []))
    except (UnicodeError, ValueError, RecursionError):
        return _unavailable("Core returned an unreadable discovery response.")
    return {"available": True, "version": 1, "capabilities": capabilities,
            "interfaces": interfaces, "message": "Core answered the version 1 discovery request."}


# ---- Connected app: activity log (Core hub plan, stage 1) ----------------------
# Finances reports only operational facts: which command ran, whether it finished,
# how long it took and the error type. Never amounts, prices, names or records.
DEFAULT_SOCKET = Path.home() / ".accessibility-core" / "core.sock"
TOKEN_FILE = "core-activity.token"
ACTIVITY_SCOPE = "app.activity.v1"
DEFAULT_APP_ID = "accessible-finances"
VALID_APP_IDS = ("accessible-finances", "accessible-budget")
_LABEL = re.compile(r"[a-z0-9][a-z0-9._-]{0,47}")


def _request(message, socket_path=None, timeout=0.5):
    path = Path(socket_path).expanduser() if socket_path is not None else DEFAULT_SOCKET
    folder, endpoint = path.parent.lstat(), path.lstat()
    if (not stat.S_ISDIR(folder.st_mode) or not stat.S_ISSOCK(endpoint.st_mode)
            or any(info.st_uid != os.getuid() or info.st_mode & 0o077 for info in (folder, endpoint))):
        raise OSError("Core requires a private, owner-only local socket.")
    deadline = time.monotonic() + timeout
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(str(path))
        client.sendall(json.dumps({"version": 1, **message}).encode() + b"\n")
        data = bytearray()
        while len(data) <= 65536 and b"\n" not in data:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            client.settimeout(remaining)
            part = client.recv(4096)
            if not part:
                break
            data.extend(part)
    reply = json.loads(data.decode("utf-8"))
    if not isinstance(reply, dict):
        raise ValueError("Unreadable Core reply.")
    return reply


def _read_token_file(path):
    try:
        fd = os.open(Path(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            return None
        data = stream.read(66)
    return data[:-1].decode("ascii") if re.fullmatch(rb"[a-f0-9]{64}\n", data) else None


def _read_token(state):
    return _read_token_file(Path(state) / TOKEN_FILE)


def _suite_token_path(app_id=DEFAULT_APP_ID, socket_path=None, suite_tokens_dir=None):
    if app_id not in VALID_APP_IDS:
        raise ValueError(f"Unsupported suite app id: {app_id}")
    if suite_tokens_dir is not None:
        base = Path(suite_tokens_dir).expanduser()
    elif socket_path is not None:
        base = Path(socket_path).expanduser().parent / "suite-tokens"
    else:
        base = DEFAULT_SOCKET.parent / "suite-tokens"
    return base / f"{app_id}.token"


def _resolve_token(state=None, app_id=DEFAULT_APP_ID, socket_path=None, suite_tokens_dir=None):
    if state is not None:
        manual = _read_token_file(Path(state) / TOKEN_FILE)
        if manual is not None:
            return manual, "manual"
    suite = _read_token_file(_suite_token_path(app_id, socket_path=socket_path, suite_tokens_dir=suite_tokens_dir))
    if suite is not None:
        return suite, "suite"
    return None, None


def connect(token, state, socket_path=None, app_id=DEFAULT_APP_ID):
    title = "Accessible Budget" if app_id == "accessible-budget" else "Accessible Finances"
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{64}", token.strip()):
        raise ValueError(f"Paste the 64-character token from Accessibility Core → Connect {title}.")
    token = token.strip()
    try:
        reply = _request({"action": "app.scopes", "token": token}, socket_path, timeout=1)
    except (OSError, ValueError):
        raise ValueError("Accessibility Core is not running. Start it in the Core panel and try again.")
    if ACTIVITY_SCOPE not in reply.get("scopes", []):
        raise ValueError(f"Core did not accept this token. In Core choose Connect {title} for a new one.")
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = state / (TOKEN_FILE + ".new")
    temp.unlink(missing_ok=True)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(token + "\n")
    os.replace(temp, state / TOKEN_FILE)
    report("core-connect", "finished", 0, state=state, socket_path=socket_path, app_id=app_id)
    return {"connected": True, "message": f"{title} now sends its activity log to Accessibility Core. "
            "It sends command names, outcomes and timings only, never amounts or prices."}


def disconnect(state):
    (Path(state) / TOKEN_FILE).unlink(missing_ok=True)
    return {"connected": False, "message": "Accessible Finances stopped sending activity to Core."}


def connection(state, app_id=DEFAULT_APP_ID, socket_path=None, suite_tokens_dir=None):
    token, source = _resolve_token(state, app_id=app_id, socket_path=socket_path, suite_tokens_dir=suite_tokens_dir)
    connected = token is not None
    if source == "suite":
        message = "Sending activity to Core via suite auto-pairing."
    elif connected:
        message = "Sending activity to Core."
    else:
        message = "Not sending activity to Core."
    return {"connected": connected, "source": source, "app_id": app_id, "message": message}


def report(operation, status, duration_ms, cause="-", run="-", state=None, socket_path=None,
           app_id=DEFAULT_APP_ID, suite_tokens_dir=None):
    """Best effort. Returns True when Core stored or already had the event; never raises."""
    try:
        token, _ = _resolve_token(state, app_id=app_id, socket_path=socket_path, suite_tokens_dir=suite_tokens_dir)
        if token is None:
            return False
        cause = cause if cause == "-" or _LABEL.fullmatch(cause) else "error"
        event = {"time": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 "operation": operation if _LABEL.fullmatch(operation) else "command",
                 "status": status, "duration_ms": max(0, min(int(duration_ms), 86_400_000)),
                 "cause": cause, "run": run}
        reply = _request({"action": "activity.report", "token": token, "events": [event]}, socket_path)
        return "error" not in reply
    except Exception:  # noqa: BLE001 - Core is optional; reporting must never break Finances.
        return False
