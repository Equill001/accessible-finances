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
        result = subprocess.run([sys.executable, "-I", str(LAB), "--database", str(database or self.db), "--json",
                                 "--recorder-state", str(Path(self.folder.name) / "recorder"), *args],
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
        self.assertEqual(len(self.run_lab("export", str(export))["files"]), 5)
        self.assertIn("simulated research results", (export / "report.txt").read_text())
        self.assertIn("Practice data is synthetic", (export / "evaluation.txt").read_text())

    def test_evaluate_command_reports_plainly(self):
        self.run_lab("compare", "--strategy", "fairvalue")
        self.run_lab("tick", "--count", "48")
        report = self.run_lab("evaluate", "--source", "fixture", "--controls", "2")
        self.assertEqual(len(report["results"]), 3)
        self.assertIn("not supported", report["text"])
        self.assertIn("error", self.run_lab("evaluate", "--controls", "999", ok=False))

    def test_batch_practice_and_started_agent_with_loss_limit(self):
        reply = self.run_lab("create", "--name", "Careful", "--cohort", "crypto", "--max-loss-pct", "5", "--start")
        self.assertIn("Created and started", reply["message"])
        self.assertEqual(self.run_lab("tick", "--count", "10")["remaining"], 38)
        self.assertEqual(self.run_lab("tick", "--count", "10000")["remaining"], 0)
        self.assertTrue(self.run_lab("tick")["complete"])
        (agent,) = self.run_lab("status")["agents"]
        # The 5% limit is reached during the synthetic series: the agent pauses and stops observing.
        self.assertEqual((agent["max_loss_pct"], agent["status"]), ("5", "paused"))
        self.assertLess(agent["frames"], 48)
        self.assertLessEqual(float(agent["pnl"]), -1.25)
        self.assertIn("one observation at a time",
                      self.run_lab("tick", "--source", "live", "--count", "2", ok=False)["error"])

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

    def test_pause_all_also_pauses_the_recorder(self):
        self.run_lab("pause-all")
        self.assertTrue((Path(self.folder.name) / "recorder" / "paused").exists())
        self.assertEqual(self.run_lab("recorder", "run-once")["outcome"], "paused")
        self.assertFalse(self.run_lab("recorder", "resume")["paused"])
        self.assertIn("--allow-spot", self.run_lab("recorder", "install", ok=False)["error"])

    def test_core_probe_is_optional(self):
        result = self.run_lab("core", "--socket", str(Path(self.folder.name) / "absent.sock"))
        self.assertFalse(result["available"])


if __name__ == "__main__":
    unittest.main()
