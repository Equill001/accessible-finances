"""The experiment judge follows the registered rules, and electricity is counted honestly."""
import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from finance_lab import judge, recorder
from finance_lab.engine import Lab
from finance_lab.markets import fixture_frames

COSTS = {"price_per_kwh": "0.20", "busy_watts": "10", "awake_watts": "0"}


class JudgeTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def test_verdict_needs_every_rule_and_enough_trades_to_reject(self):
        self.assertEqual(judge.verdict([True, True, True, True], 30), "supported")
        self.assertEqual(judge.verdict([True, True, False, True], 12), "not enough data yet")
        self.assertEqual(judge.verdict([False, True, True, True], 45), "not supported")
        self.assertEqual(judge.verdict([True, True, True, False], 45), "not supported")

    def test_electricity_arithmetic(self):
        # 3,600 observations x 1 second x 10 W = 10 Wh = 0.01 kWh; at $0.20 that is 0.2 cents.
        power = judge.electricity(3600, 0, COSTS, D(1))
        self.assertEqual(power["kwh"], D("0.01"))
        self.assertEqual(power["total"], D("0.002"))
        # Keeping a 12 W Mac awake for 24 hours = 0.288 kWh = 5.76 cents at $0.20.
        awake = judge.electricity(0, 24, {**COSTS, "awake_watts": "12"}, D(1))
        self.assertEqual(awake["total"], D("0.0576"))

    def test_costs_are_validated_and_saved(self):
        path = self.root / "costs.json"
        self.assertEqual(judge.load_costs(path), judge.DEFAULT_COSTS)
        text = judge.save_costs(path, price_per_kwh="$0.15", awake_watts="12")
        self.assertIn("$0.15 per kilowatt-hour", text)
        self.assertIn("12 watts", text)
        for bad in ({"price_per_kwh": "abc"}, {"price_per_kwh": "-1"}, {"busy_watts": "5000"}):
            with self.assertRaises(ValueError):
                judge.save_costs(path, **bad)
        self.assertEqual(json.loads(path.read_text())["price_per_kwh"], "0.15")

    def test_recorder_measures_computer_time_and_judge_uses_it(self):
        state = self.root / "recorder"
        self.assertEqual(judge.measured_cpu_seconds(state), (judge.FALLBACK_CPU_SECONDS, 0))
        recorder.record_once(self.root / "lab.sqlite3", state, record=lambda db: "ok", disk_free=lambda p: 10 ** 12)
        entry = json.loads((state / "log.jsonl").read_text().splitlines()[-1])
        self.assertGreater(entry["cpu_seconds"], 0)
        average, count = judge.measured_cpu_seconds(state)
        self.assertEqual(count, 1)
        self.assertEqual(average, D(str(entry["cpu_seconds"])))

    def test_no_comparison_gives_plain_guidance(self):
        lab = Lab(":memory:")
        result = judge.judge(lab, "live", costs=COSTS)
        self.assertIsNone(result["verdict"])
        self.assertIn("Shift-Command-N", result["text"])
        lab.create_comparison("25", source="live", strategy="momentum")  # momentum is not experiment E1
        self.assertIsNone(judge.judge(lab, "live", costs=COSTS)["verdict"])
        lab.close()

    def test_practice_run_is_judged_and_labelled_as_demonstration(self):
        lab = Lab(":memory:")
        lab.create_comparison("25", strategy="fairvalue")
        for frame in fixture_frames():
            lab.step(frame)
        result = judge.judge(lab, "fixture", costs={**COSTS, "awake_watts": "12"})
        text = result["text"]
        self.assertTrue(text.startswith("Practice data: this is a demonstration"))
        self.assertEqual(result["verdict"], "not enough data yet")
        self.assertEqual(result["observations"], 48)
        self.assertFalse(result["checks"][2])
        for phrase in ("Rule 1", "Rule 2", "Rule 3, at least 30 trades: not yet", "Rule 4", "Electricity: about",
                       "Each agent is charged the full amount", "Compared with a crypto miner",
                       "Other fair-value agents"):
            self.assertIn(phrase, text)
        first, second = (D(h) for h in result["halves"])
        self.assertEqual((first + second).quantize(D("0.0001")), D(result["over_cash"]))
        self.assertGreater(D(result["electricity"]), 0)
        lab.close()


if __name__ == "__main__":
    unittest.main()
