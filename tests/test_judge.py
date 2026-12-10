"""The experiment judge follows the registered rules, and electricity is counted honestly."""
import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from finance_lab import judge, recorder, shadow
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


    def test_trades_needed_matches_the_square_rule(self):
        self.assertEqual(judge.trades_needed(D("0.02")), 2500)
        self.assertEqual(judge.trades_needed(D("0.01")), 10000)
        self.assertEqual(judge.trades_needed(D("0.05")), 400)
        self.assertIsNone(judge.trades_needed(0))
        few, info = judge.precision([D("0.1")] * 3)
        self.assertIn("too few", few)
        self.assertIn("3 closed trades", few)
        results = [D("0.4"), D("-0.3"), D("0.5"), D("-0.2"), D("0.35"), D("-0.25")]
        text, info = judge.precision(results)
        self.assertEqual(info["closed_trades"], 6)
        self.assertIn("standard errors", text)
        self.assertGreater(info["needed"], 6)

    def test_closed_trades_pairs_buys_with_sales_and_settlements(self):
        lab = Lab(":memory:")
        lab.create_comparison("25", strategy="fairvalue")
        for frame in fixture_frames():
            lab.step(frame)
        fv = next(a for a in lab.agents() if a["strategy"] == "fairvalue" and a["cohort"] == "prediction-informed")
        results = judge.closed_trades(lab, fv["id"])
        self.assertEqual(len(results), 1)
        # Bought 31 contracts for $7.471 plus a 40-cent fee; they settled NO and paid nothing.
        self.assertEqual(results[0], (D(0) - D("7.871")) / 31)
        lab.close()

    def test_live_run_exported_and_replayed_gives_the_same_verdict(self):
        """The replication path: anyone with frames.jsonl can re-run E1 and get the same numbers."""
        import re
        from datetime import datetime
        from finance_lab.markets import replay_frames
        frames = list(fixture_frames())
        start = datetime.fromisoformat(frames[0]["timestamp"].replace("Z", "+00:00"))

        def squeeze(match):  # one-minute spacing, like the live recorder
            moment = datetime.fromisoformat(match.group(0).replace("Z", "+00:00"))
            return (start + (moment - start) / 5).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        live = Lab(self.root / "live.sqlite3")
        live.create_comparison("25", source="live", strategy="fairvalue")
        for frame in frames:
            text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z", squeeze, json.dumps({**frame, "source": "live"}))
            live.step(json.loads(text))
        self.assertGreater(sum(a["fills"] for a in live.agents()), 0)
        original = judge.judge(live, "live", costs=COSTS)
        live.export(self.root / "export")
        live.close()
        again = Lab(":memory:")
        again.create_comparison("25", source="replay", strategy="fairvalue")
        for frame in replay_frames(self.root / "export" / "frames.jsonl"):
            again.step(frame)
        replayed = judge.judge(again, "replay", costs=COSTS)
        self.assertEqual(replayed["text"], original["text"])
        self.assertEqual(replayed["over_control"], original["over_control"])
        again.close()


class ShadowTests(unittest.TestCase):
    def test_no_trades_explains_itself(self):
        lab = Lab(":memory:")
        result = shadow.report(lab, "fixture")
        self.assertEqual(result["orders"], 0)
        self.assertIn("No order is ever sent", result["text"])
        lab.close()

    def test_tickets_rebuild_orders_from_the_quote_seen(self):
        lab = Lab(":memory:")
        lab.create_comparison("25", strategy="fairvalue")
        frames = list(fixture_frames())
        for frame in frames:
            lab.step(frame)
        result = shadow.report(lab, "fixture")
        fills = sum(1 for a in lab.agents() if a["strategy"] not in ("cash", "passive")
                    for r in lab.records(a["id"]) if r["kind"] == "fill")
        self.assertEqual(result["orders"], fills)
        first = next(t for t in result["tickets"] if t["symbol"] == "FIXTURE-BTC-26JAN0514-T60000")
        seen = next(f for f in frames if f["timestamp"] == first["decided_at"])["prediction"]
        self.assertEqual(first["venue"], "Kalshi")
        self.assertEqual(D(first["limit_price"]), D(str(seen["ask"])))
        self.assertEqual(D(first["gap_each"]), D(first["paper_price"]) - D(first["limit_price"]))
        self.assertEqual(first["depth_ok"], D(first["quantity"]) <= D(str(seen["ask_size"])))
        total = sum((D(t["gap_total"]) for t in result["tickets"]), D(0))
        self.assertEqual(total, D(result["gap_total"]))
        for phrase in ("No order was or can be sent", "Enough quantity displayed", "Quote fresh",
                       "Would have sent to Kalshi"):
            self.assertIn(phrase, result["text"])
        self.assertEqual(len(shadow.report(lab, "fixture", [first["agent"]])["tickets"]),
                         sum(1 for t in result["tickets"] if t["agent"] == first["agent"]))
        lab.close()

    def test_shadow_module_cannot_send_orders(self):
        source = Path(shadow.__file__).read_text()
        for forbidden in ("urllib", "http.client", "socket", "requests", "subprocess"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
