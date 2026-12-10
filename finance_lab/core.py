"""Optional, read-only discovery for Accessibility Core's local v1 service."""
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
