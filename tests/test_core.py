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


CORE = Path(__file__).resolve().parents[2] / "accessibility-core" / "core.py"


@unittest.skipUnless(CORE.is_file(), "Accessibility Core checkout is beside Finances")
class CoreActivityTests(unittest.TestCase):
    """Finances reports command outcomes to a real, disposable Core and nothing else."""

    def setUp(self):
        import select, subprocess, sys
        fixture = tempfile.TemporaryDirectory(dir="/private/tmp", prefix="af-core-")
        self.addCleanup(fixture.cleanup)
        root = Path(fixture.name).resolve()
        self.core_state, self.state, self.db = root / "core", root / "finances", root / "experiment.sqlite3"
        self.core_state.mkdir(mode=0o700)
        self.socket = self.core_state / "core.sock"
        self.core = lambda *a: subprocess.run([sys.executable, str(CORE), "--state", str(self.core_state), *a],
                                              capture_output=True, text=True, check=True, timeout=10)
        self.token = self.core("grant-app", "accessible-finances").stdout.splitlines()[-1]
        service = subprocess.Popen([sys.executable, str(CORE), "--state", str(self.core_state), "serve"],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (service.terminate(), service.communicate(timeout=5)))
        self.assertTrue(select.select([service.stdout], [], [], 5)[0])

    def lab(self, *args, stdin="", ok=True):
        import subprocess, sys
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parents[1] / "lab.py"),
                                 "--database", str(self.db), "--json", "--core-state", str(self.state),
                                 "--recorder-state", str(self.state / "recorder"), *args],
                                input=stdin, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def test_connect_report_and_disconnect(self):
        from finance_lab import core
        self.assertFalse(core.report("status", "finished", 1, state=self.state, socket_path=self.socket))
        self.lab("core", "connect", "--socket", str(self.socket), stdin=json.dumps({"token": "0" * 64}), ok=False)
        reply = json.loads(self.lab("core", "connect", "--socket", str(self.socket),
                                    stdin=json.dumps({"token": self.token})).stdout)
        self.assertTrue(reply["connected"])
        self.assertEqual((self.state / core.TOKEN_FILE).stat().st_mode & 0o777, 0o600)
        self.assertTrue(core.report("tick", "finished", 12, state=self.state, socket_path=self.socket))
        self.assertTrue(core.report("export", "failed", 3, cause="Not A Label!", state=self.state,
                                    socket_path=self.socket))
        listed = self.core("app-activity").stdout
        self.assertIn("accessible-finances. tick finished after 12 ms.", listed)
        self.assertIn("export failed after 3 ms. Cause: error.", listed)
        self.assertIn("core-connect finished", listed)
        # Core being off never raises.
        self.assertFalse(core.report("tick", "finished", 1, state=self.state, socket_path=self.state / "nope.sock"))
        self.assertFalse(json.loads(self.lab("core", "disconnect").stdout)["connected"])
        self.assertFalse(core.report("tick", "finished", 1, state=self.state, socket_path=self.socket))

    def test_suite_token_fallback_and_manual_precedence(self):
        from finance_lab import core
        suite_dir = self.core_state / "suite-tokens"
        suite_dir.mkdir(mode=0o700, exist_ok=True)
        fin_token = self.core("grant-app", "accessible-finances").stdout.splitlines()[-1]
        budget_token = self.core("grant-app", "accessible-budget").stdout.splitlines()[-1]
        (suite_dir / "accessible-finances.token").write_text(fin_token + "\n", encoding="ascii")
        (suite_dir / "accessible-finances.token").chmod(0o600)
        (suite_dir / "accessible-budget.token").write_text(budget_token + "\n", encoding="ascii")
        (suite_dir / "accessible-budget.token").chmod(0o600)

        # Fallback works for both apps when core-activity.token is absent.
        status_fin = json.loads(self.lab("--app-id", "accessible-finances", "core", "status",
                                         "--socket", str(self.socket)).stdout)
        self.assertTrue(status_fin["activity"]["connected"])
        self.assertEqual(status_fin["activity"]["source"], "suite")
        status_budget = json.loads(self.lab("--app-id", "accessible-budget", "core", "status",
                                            "--socket", str(self.socket)).stdout)
        self.assertTrue(status_budget["activity"]["connected"])
        self.assertEqual(status_budget["activity"]["source"], "suite")

        self.assertTrue(core.report("status", "finished", 4, state=self.state, socket_path=self.socket,
                                    app_id="accessible-finances"))
        self.assertTrue(core.report("household-summary", "finished", 7, state=self.state, socket_path=self.socket,
                                    app_id="accessible-budget"))
        listed = self.core("app-activity").stdout
        self.assertIn("accessible-finances. status finished after 4 ms.", listed)
        self.assertIn("accessible-budget. household-summary finished after 7 ms.", listed)

        # Manual core-activity.token takes precedence over suite-tokens.
        (self.state).mkdir(parents=True, exist_ok=True, mode=0o700)
        manual_file = self.state / core.TOKEN_FILE
        manual_file.write_text(self.token + "\n", encoding="ascii")
        manual_file.chmod(0o600)
        status_manual = json.loads(self.lab("--app-id", "accessible-budget", "core", "status",
                                            "--socket", str(self.socket)).stdout)
        self.assertEqual(status_manual["activity"]["source"], "manual")

        # Insecure suite token permissions are ignored.
        manual_file.unlink()
        (suite_dir / "accessible-budget.token").chmod(0o644)
        self.assertFalse(core.report("household-summary", "finished", 2, state=self.state, socket_path=self.socket,
                                     app_id="accessible-budget"))
