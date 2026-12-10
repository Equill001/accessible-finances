"""The optional Core probe must send only a local discovery message."""
import json
import os
import stat
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from finance_lab.core import discover


class CoreDiscoveryTests(unittest.TestCase):
    def probe(self, packets, permissions=0o600):
        folder = SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_uid=os.getuid())
        endpoint = SimpleNamespace(st_mode=stat.S_IFSOCK | permissions, st_uid=os.getuid())
        with patch.object(Path, "lstat", side_effect=[folder, endpoint]), \
                patch("finance_lab.core.socket.socket") as constructor:
            client = constructor.return_value.__enter__.return_value
            client.recv.side_effect = packets
            result = discover("/fixture/core.sock")
        return result, client

    def test_uses_discovery_only_and_returns_sanitized_names(self):
        result, client = self.probe([
            b'{"version":1,"resources":[{"capability":"text.characters",',
            b'"ignored":"private"}],"interfaces":["assets.settings.v1"]}\n'])
        self.assertTrue(result["available"])
        self.assertEqual(result["capabilities"], ["text.characters"])
        self.assertEqual(result["interfaces"], ["assets.settings.v1"])
        client.connect.assert_called_once_with("/fixture/core.sock")
        self.assertEqual(json.loads(client.sendall.call_args.args[0]),
                         {"version": 1, "action": "discover"})
        self.assertNotIn("private", str(result))

    def test_missing_socket_allows_standalone_operation(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertFalse(discover(Path(directory) / "absent")["available"])

    def test_rejects_public_socket_before_connecting(self):
        result, client = self.probe([], permissions=0o666)
        self.assertFalse(result["available"])
        client.connect.assert_not_called()

    def test_invalid_frames_and_incompatible_versions_fail_closed(self):
        for frame in (b'', b'x\n', b'{"version":true,"resources":[]}\n',
                      b'{"version":2,"resources":[]}\n', b'{}\n{}\n',
                      b'{"version":1,"resources":[{}]}\n',
                      b'{"version":1,"resources":[],"interfaces":["a\\nb"]}\n'):
            with self.subTest(frame=frame):
                result, _ = self.probe([frame, b''])
                self.assertFalse(result["available"])
                self.assertEqual(result["interfaces"], [])
