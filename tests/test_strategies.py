"""Fair-value and random-control strategies, Kalshi fees, and the plain-language summary."""
import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

from finance_lab import engine
from finance_lab.engine import Lab, fair_probability, fee, strike_of, volatility
from finance_lab.markets import choose_contract, fixture_frames

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lab as cli  # noqa: E402


def history(prices, start=0, step=60):
    return [[f"2026-01-05T14:{(start + i * step) // 60:02d}:{(start + i * step) % 60:02d}Z", str(p)]
            for i, p in enumerate(prices)]


class ModelTests(unittest.TestCase):
    def test_fair_probability_behaves_sensibly(self):
        sigma = 0.0001
        at_strike = fair_probability(60000, 60000, sigma, 3600)
        self.assertAlmostEqual(at_strike, 0.5, delta=0.01)
        self.assertGreater(fair_probability(61000, 60000, sigma, 3600), 0.9)
        self.assertLess(fair_probability(59000, 60000, sigma, 3600), 0.1)
        # More time means more uncertainty, pulling the estimate toward even odds.
        self.assertLess(fair_probability(60500, 60000, sigma, 36000), fair_probability(60500, 60000, sigma, 3600))
        self.assertIsNone(fair_probability(60000, 60000, sigma, 0))

    def test_volatility_needs_enough_history(self):
        self.assertIsNone(volatility(history([100] * 5)))
        self.assertIsNone(volatility(history([100] * 20)))  # no movement gives no usable estimate
        moving = volatility(history([100, 101] * 8))
        self.assertGreater(moving, 0)

    def test_strike_comes_from_frame_or_ticker(self):
        self.assertEqual(strike_of({"symbol": "X", "strike": "48749.99"}), "48749.99")
        self.assertEqual(strike_of({"symbol": "KXBTCD-26DEC1017-T48749.99"}), "48749.99")
        self.assertIsNone(strike_of({"symbol": "KXBTC-26DEC1017-B48750"}))

    def test_kalshi_strike_is_read_from_greater_contracts_only(self):
        from datetime import datetime, timedelta, timezone
        now = datetime(2026, 12, 10, 6, 0, tzinfo=timezone.utc)
        base = {"ticker": "KXBTCD-A-T1", "status": "active", "yes_bid_dollars": "0.48", "yes_ask_dollars": "0.51",
                "yes_bid_size_fp": "10", "yes_ask_size_fp": "10",
                "close_time": (now + timedelta(hours=2)).isoformat().replace("+00:00", "Z")}
        self.assertEqual(choose_contract([{**base, "strike_type": "greater", "floor_strike": 48749.99}], now)["strike"],
                         "48749.99")
        self.assertNotIn("strike", choose_contract([{**base, "strike_type": "between", "floor_strike": 1}], now))


class FeeTests(unittest.TestCase):
    def test_kalshi_formula_for_new_agents_and_flat_rate_kept_for_old(self):
        self.assertEqual(fee(D("0.50"), D(10), "prediction"), D("0.18"))  # 0.07 x 10 x 0.25 = 0.175, rounded up
        self.assertEqual(fee(D("0.95"), D(10), "prediction"), D("0.04"))  # cheap near certainty
        self.assertEqual(fee(D("0.50"), D(10), "prediction", "paper-v1"), D("0.10"))
        self.assertEqual(fee(D("50000"), D("0.001"), "spot"), D("0.30"))

    def test_new_agents_record_the_engine_version(self):
        lab = Lab(":memory:")
        lab.create("x", "crypto", "10")
        self.assertEqual(lab.agents()[0]["engine"], "paper-v2")
        lab.close()


class StrategyRunTests(unittest.TestCase):
    def setUp(self):
        self.lab = Lab(":memory:")
        self.ids = self.lab.create_comparison("25", strategy="fairvalue")
        for frame in fixture_frames():
            self.lab.step(frame)
        self.agents = {a["name"]: a for a in self.lab.agents()}

    def tearDown(self):
        self.lab.close()

    def test_plan_has_cross_market_agents_controls_and_benchmarks(self):
        strategies = sorted(a["strategy"] for a in self.agents.values())
        self.assertEqual(strategies, ["cash", "fairvalue", "fairvalue", "fairvalue", "passive", "random", "random"])
        self.assertEqual(len({a["comparison"] for a in self.agents.values()}), 1)

    def test_decisions_show_their_reasoning_and_wait_for_history(self):
        agent = self.agents["Fair value: prediction trades"]["id"]
        decisions = [r for r in self.lab.records(agent) if r["kind"] == "decision"]
        self.assertIn("Not enough Bitcoin price history", decisions[0]["data"]["notes"]["reason"])
        estimates = [d["data"]["notes"] for d in decisions if "fair" in d["data"]["notes"]]
        self.assertTrue(estimates)
        for note in estimates:
            self.assertTrue(0 <= note["fair"] <= 1)
            self.assertIn("minutes_left", note)

    def test_orders_never_use_future_information(self):
        """Each decision sees only frames up to its own time; fills happen at a later quote."""
        for name in ("Fair value: prediction trades", "Fair value: both markets"):
            agent = self.agents[name]["id"]
            for record in self.lab.records(agent):
                if record["kind"] == "fill":
                    data = record["data"]
                    self.assertLess(engine.instant(data["signal_time"]), engine.instant(record["timestamp"]))

    def test_random_control_is_reproducible(self):
        again = Lab(":memory:")
        again.create_comparison("25", strategy="fairvalue")
        for frame in fixture_frames():
            again.step(frame)
        before = {a["name"]: (a["equity"], a["fills"]) for a in self.lab.agents()}
        after = {a["name"]: (a["equity"], a["fills"]) for a in again.agents()}
        self.assertEqual(before, after)
        again.close()

    def test_fair_value_needs_both_markets(self):
        with self.assertRaises(ValueError):
            self.lab.create("x", "prediction", "10", strategy="fairvalue")
        with self.assertRaises(ValueError):
            self.lab.create_comparison("25", strategy="random")

    def test_summary_is_plain_and_honest(self):
        text = cli.summary_text(self.lab.agents())
        self.assertTrue(text.startswith("Summary. Simulated money only."))
        self.assertIn("than holding cash", text)
        self.assertIn("random no-skill control", text)
        self.assertIn("Too few trades to tell skill from luck", text)
        self.assertNotIn("Holding cash (benchmark) gained", text)  # cash is the yardstick, not a line of its own

    def test_old_wallets_without_history_still_advance(self):
        lab = Lab(":memory:")
        agent = lab.create("old", "hybrid", "25", strategy="fairvalue")
        lab.set_status(agent, "running")
        row = lab.db.execute("SELECT wallet FROM agents WHERE id=?", (agent,)).fetchone()
        wallet = json.loads(row[0])
        del wallet["history"]
        lab.db.execute("UPDATE agents SET wallet=? WHERE id=?", (json.dumps(wallet), agent))
        lab.step(next(fixture_frames()))
        self.assertEqual(lab.agents()[0]["frames"], 1)
        lab.close()


if __name__ == "__main__":
    unittest.main()
