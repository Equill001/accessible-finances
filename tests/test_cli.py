"""End-to-end command-line recovery interface, offline only."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parent.parent / "lab.py"


class CliTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = Path(self.folder.name) / "experiment.sqlite3"

    def tearDown(self):
        self.folder.cleanup()

    def run_lab(self, *args, ok=True, database=None):
        result = subprocess.run([sys.executable, "-I", str(LAB), "--database", str(database or self.db), "--json", *args],
                                capture_output=True, text=True, timeout=60)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0)
        return json.loads(result.stderr)

    def test_full_offline_workflow(self):
        self.assertEqual(len(self.run_lab("compare", "--capital", "50")["ids"]), 7)
        self.assertIn("Created paused agent", self.run_lab("create", "--name", "My idea", "--cohort", "hybrid")["message"])
        for _ in range(48):
            self.assertFalse(self.run_lab("tick")["complete"])
        self.assertTrue(self.run_lab("tick")["complete"])
        status = self.run_lab("status")
        self.assertEqual(len(status["agents"]), 8)
        self.assertIn("Starting balance $50.00", status["report_text"])
        self.assertIn("Paused 7", self.run_lab("pause-all")["message"])
        self.assertEqual(self.run_lab("control", "8", "terminated")["message"], "Agent 8 is terminated.")
        self.assertIn("error", self.run_lab("control", "8", "running", ok=False))
        export = Path(self.folder.name) / "export"
        self.assertEqual(len(self.run_lab("export", str(export))["files"]), 4)
        self.assertIn("simulated research results", (export / "report.txt").read_text())

    def test_live_tick_without_permission_contacts_nothing(self):
        error = self.run_lab("tick", "--source", "live", ok=False)["error"]
        self.assertIn("--allow-spot", error)

    def test_replay_refuses_an_existing_experiment_and_synthetic_only_files(self):
        recording = Path(self.folder.name) / "frames.jsonl"
        recording.write_text("")
        self.run_lab("status")
        self.assertIn("error", self.run_lab("replay", str(recording), ok=False))
        fresh = Path(self.folder.name) / "replay.sqlite3"
        self.assertIn("no observations", self.run_lab("replay", str(recording), ok=False, database=fresh)["error"])

    def test_core_probe_is_optional(self):
        result = self.run_lab("core", "--socket", str(Path(self.folder.name) / "absent.sock"))
        self.assertFalse(result["available"])


if __name__ == "__main__":
    unittest.main()
