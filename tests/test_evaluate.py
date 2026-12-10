"""Evaluation against the pre-registered criteria, random-entry nulls and data-gap reporting."""
import json
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from finance_lab import evaluate as ev
from finance_lab import recorder
from finance_lab.engine import Lab
from finance_lab.markets import fixture_frames


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.lab = Lab(":memory:")
        self.lab.create_comparison("25", strategy="fairvalue")
        for frame in fixture_frames():
            self.lab.step(frame)

    def tearDown(self):
        self.lab.close()

    def test_reports_each_strategy_agent_with_all_four_checks(self):
        report = ev.evaluate(self.lab, "fixture", controls=5)
        self.assertEqual(len(report["results"]), 3)  # three fair-value agents; controls and benchmarks excluded
        for result in report["results"]:
            self.assertEqual(set(result["checks"]), {"beats_cash", "beats_random_control",
                                                     "enough_trades", "same_sign_both_halves"})
            self.assertFalse(result["supported"])  # 48 synthetic frames can never give 30 trades
            self.assertEqual(result["random_null"]["controls"], 5)
        self.assertIn("Practice data is synthetic", report["text"])
        self.assertIn("not supported", report["text"])
        self.assertIn("not real money", report["text"])

    def test_evaluation_changes_nothing(self):
        before = (json.dumps(self.lab.agents()), len(self.lab.records()))
        ev.evaluate(self.lab, "fixture", controls=3)
        self.assertEqual((json.dumps(self.lab.agents()), len(self.lab.records())), before)

    def test_random_null_runs_differ_and_are_reproducible(self):
        agent = next(a for a in self.lab.agents() if a["cohort"] == "prediction-informed")
        frames = ev._frames_for(self.lab, agent)
        first = ev.random_null(frames, agent, 8)
        self.assertEqual(first, ev.random_null(frames, agent, 8))
        self.assertGreater(len(set(first)), 1)  # different seeds take different trades

    def test_no_comparison_and_limits(self):
        empty = Lab(":memory:")
        self.assertIn("no matched comparison", ev.evaluate(empty, "live")["text"])
        empty.close()
        with self.assertRaises(ValueError):
            ev.evaluate(self.lab, "fixture", controls=1000)

    def test_split_half_and_gaps(self):
        series = [("2026-01-05T14:00:00Z", D(25)), ("2026-01-05T14:10:00Z", D(26)),
                  ("2026-01-05T14:20:00Z", D(27)), ("2026-01-05T14:30:00Z", D(24))]
        self.assertEqual(ev.split_half(series, D(25)), (D(1), D(-2)))
        self.assertIsNone(ev.split_half(series[:2], D(25)))
        frames = [{"timestamp": t} for t in ("2026-01-05T14:00:00Z", "2026-01-05T14:01:00Z",
                                              "2026-01-05T16:01:00Z", "2026-01-05T16:02:00Z")]
        count, longest = ev.gaps(frames)
        self.assertEqual((count, longest), (1, timedelta(hours=2)))


class RecorderStallTests(unittest.TestCase):
    def test_stall_needs_three_intervals_and_at_least_ten_minutes(self):
        now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        recent = {"last_attempt": "2026-12-10T11:55:00Z"}
        old = {"last_attempt": "2026-12-10T11:40:00Z"}
        self.assertFalse(recorder._stalled(recent, 60, now))
        self.assertTrue(recorder._stalled(old, 60, now))
        self.assertFalse(recorder._stalled(old, 3600, now))  # hourly recording may wait three hours
        self.assertFalse(recorder._stalled({}, 60, now))


if __name__ == "__main__":
    unittest.main()
