"""Background recorder. Uses temporary folders and a fake launchctl: nothing is installed."""
import json
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path

from finance_lab import recorder

PROJECT = Path(__file__).resolve().parent.parent
PLENTY = lambda path: 10 * 1024 ** 3  # noqa: E731


class RecordOnceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.state = self.root / "state"
        self.database = self.root / "experiment.sqlite3"

    def tearDown(self):
        self.folder.cleanup()

    def log(self):
        return [json.loads(line) for line in (self.state / "log.jsonl").read_text().splitlines()]

    def test_success_updates_status_and_log(self):
        status = recorder.record_once(self.database, self.state, record=lambda db: "Recorded one live observation.",
                                      disk_free=PLENTY)
        self.assertEqual((status["outcome"], status["recorded"], status["consecutive_failures"]), ("recorded", 1, 0))
        self.assertEqual(status["last_success"], status["last_attempt"])
        self.assertEqual(recorder.read_status(self.state)["recorded"], 1)
        self.assertEqual([e["outcome"] for e in self.log()], ["recorded"])

    def test_failures_are_counted_and_reset(self):
        def broken(db):
            raise RuntimeError("Market feed is unreachable.")
        for expected in (1, 2):
            status = recorder.record_once(self.database, self.state, record=broken, disk_free=PLENTY)
            self.assertEqual((status["outcome"], status["consecutive_failures"]), ("failed", expected))
            self.assertIn("unreachable", status["message"])
        status = recorder.record_once(self.database, self.state, record=lambda db: "ok", disk_free=PLENTY)
        self.assertEqual(status["consecutive_failures"], 0)

    def test_pause_stops_recording_until_resumed(self):
        calls = []
        recorder.pause(self.state)
        status = recorder.record_once(self.database, self.state, record=calls.append, disk_free=PLENTY)
        self.assertEqual((status["outcome"], calls), ("paused", []))
        recorder.resume(self.state)
        recorder.resume(self.state)  # resuming twice is harmless
        recorder.record_once(self.database, self.state, record=lambda db: calls.append(db) or "ok", disk_free=PLENTY)
        self.assertEqual(calls, [self.database])

    def test_low_disk_space_writes_nothing(self):
        calls = []
        status = recorder.record_once(self.database, self.state, record=calls.append,
                                      disk_free=lambda path: 100 * 1024 * 1024)
        self.assertEqual((status["outcome"], calls), ("skipped", []))
        self.assertIn("disk space", status["message"])

    def test_overlapping_run_is_skipped(self):
        def nested(db):
            inner = recorder.record_once(db, self.state, record=lambda d: "inner", disk_free=PLENTY)
            self.assertEqual(inner["outcome"], "skipped")
            return "outer"
        status = recorder.record_once(self.database, self.state, record=nested, disk_free=PLENTY)
        self.assertEqual((status["outcome"], status["message"]), ("recorded", "outer"))

    def test_log_is_rotated_instead_of_growing(self):
        self.state.mkdir()
        (self.state / "log.jsonl").write_text("x" * (recorder.MAX_LOG_BYTES + 1))
        recorder.record_once(self.database, self.state, record=lambda db: "ok", disk_free=PLENTY)
        self.assertTrue((self.state / "log.1.jsonl").exists())
        self.assertEqual(len(self.log()), 1)


class LaunchAgentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.state = self.root / "Library/Application Support/Accessible Finances/Recorder"
        self.agents = self.root / "LaunchAgents"
        self.database = self.root / "Library/Application Support/Accessible Finances/Experiments/Live.sqlite3"
        self.calls = []

    def tearDown(self):
        self.folder.cleanup()

    def launchctl(self, *args):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def install(self, **kwargs):
        return recorder.install(self.database, kwargs.pop("interval", 60), source=PROJECT, state=self.state,
                                agents=self.agents, launchctl=self.launchctl, **kwargs)

    def test_install_copies_engine_and_writes_a_safe_agent(self):
        message = self.install(interval=120)
        self.assertIn("every 120 seconds", message)
        with (self.agents / f"{recorder.LABEL}.plist").open("rb") as handle:
            agent = plistlib.load(handle)
        engine = self.state / "engine"
        self.assertEqual(agent["ProgramArguments"],
                         ["/usr/bin/python3", "-I", "-B", str(engine / "lab.py"), "--database",
                          str(self.database.resolve()), "recorder", "run-once"])
        self.assertEqual((agent["StartInterval"], agent["ProcessType"]), (120, "Background"))
        self.assertTrue((engine / "finance_lab/markets.py").exists())
        self.assertFalse(list(engine.rglob("__pycache__")))
        self.assertEqual(self.calls[-1][0], "bootstrap")
        info = recorder.describe(state=self.state, agents=self.agents)
        self.assertTrue(info["installed"])
        self.assertIn("every 120 seconds", info["text"])

    def test_reinstall_replaces_and_uninstall_keeps_data(self):
        self.install()
        self.install(interval=300)
        self.assertIn(("bootout", f"gui/{__import__('os').getuid()}/{recorder.LABEL}"), self.calls)
        self.state.joinpath("status.json").write_text('{"recorded": 3}')
        self.assertIn("removed", recorder.uninstall(state=self.state, agents=self.agents, launchctl=self.launchctl))
        self.assertFalse((self.agents / f"{recorder.LABEL}.plist").exists())
        self.assertEqual(recorder.read_status(self.state)["recorded"], 3)
        self.assertIn("not installed", recorder.uninstall(state=self.state, agents=self.agents, launchctl=self.launchctl))

    def test_install_refuses_protected_folders_and_bad_intervals(self):
        self.database = self.root / "Documents/Live.sqlite3"
        with self.assertRaises(ValueError):
            self.install()
        self.database = self.root / "Library/Application Support/Accessible Finances/Live.sqlite3"
        for interval in (5, 100000):
            with self.subTest(interval=interval), self.assertRaises(ValueError):
                self.install(interval=interval)
        self.assertFalse((self.agents / f"{recorder.LABEL}.plist").exists())

    def test_failed_launch_is_reported(self):
        def refuse(*args):
            return subprocess.CompletedProcess(args, 5, "", "Bootstrap failed: 5: Input/output error")
        with self.assertRaises(RuntimeError):
            recorder.install(self.database, 60, source=PROJECT, state=self.state, agents=self.agents, launchctl=refuse)


if __name__ == "__main__":
    unittest.main()
