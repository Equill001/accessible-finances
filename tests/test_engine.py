"""Paper engine invariants: deterministic, fail-closed, and honest accounting."""
import copy
import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from finance_lab.engine import Lab, validate
from finance_lab.markets import fixture_frames


def run_comparison(capital="25"):
    lab = Lab(":memory:")
    ids = lab.create_comparison(capital)
    for frame in fixture_frames():
        lab.step(frame)
    return lab, ids


class FixtureTests(unittest.TestCase):
    def test_series_is_deterministic_and_valid(self):
        first, second = list(fixture_frames()), list(fixture_frames())
        self.assertEqual(first, second)
        self.assertEqual(len(first), 48)
        for frame in first:
            validate(frame)
            self.assertIn("Synthetic", frame["prediction"]["rules"])

    def test_each_hourly_contract_after_the_first_settles(self):
        settled = [s["symbol"] for f in fixture_frames() for s in f.get("settlements", [])]
        listed = sorted({f["prediction"]["symbol"] for f in fixture_frames()})
        self.assertEqual(settled, listed[:-1])  # the final hour is still open at the end


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.lab, self.ids = run_comparison()
        self.agents = {a["cohort"]: a for a in self.lab.agents()}

    def tearDown(self):
        self.lab.close()

    def test_equity_reconciles_for_every_agent(self):
        for a in self.agents.values():
            with self.subTest(cohort=a["cohort"]):
                expected = D(a["initial"]) + D(a["realized"]) + D(a["unrealized"]) - D(a["operating_cost"])
                self.assertEqual(D(a["equity"]), expected)
                self.assertEqual(D(a["pnl"]), D(a["equity"]) - D(a["initial"]))
                for key in ("fees", "spread_cost", "slippage_cost"):
                    self.assertGreaterEqual(D(a[key]), 0)
                self.assertGreaterEqual(D(a["cash"]), 0)

    def test_cash_benchmark_is_untouched(self):
        cash = self.agents["cash"]
        self.assertEqual((D(cash["equity"]), cash["fills"]), (D("25"), 0))

    def test_passive_benchmark_buys_once_and_holds(self):
        passive = self.agents["passive"]
        self.assertEqual(passive["fills"], 1)
        self.assertEqual([p["symbol"] for p in passive["positions"]], ["BTC-USD"])

    def test_no_closed_contract_remains_after_settlement(self):
        final = list(fixture_frames())[-1]["prediction"]["symbol"]
        for a in self.agents.values():
            for p in a["positions"]:
                if p["market"] == "prediction":
                    self.assertEqual(p["symbol"], final)
                    self.assertFalse(p["stale"])

    def test_agents_trade_only_their_authorized_markets(self):
        allowed = {"crypto": {"spot"}, "crypto-informed": {"spot"}, "passive": {"spot"},
                   "prediction": {"prediction"}, "prediction-informed": {"prediction"},
                   "hybrid": {"spot", "prediction"}, "cash": set()}
        for a in self.agents.values():
            markets = {r["data"]["market"] for r in self.lab.records(a["id"]) if r["kind"] == "fill"}
            self.assertLessEqual(markets, allowed[a["cohort"]], a["cohort"])

    def test_export_is_complete_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as folder:
            files = self.lab.export(folder)
            self.assertEqual(sorted(Path(f).name for f in files),
                             ["agents.csv", "frames.jsonl", "records.csv", "report.txt"])
            lines = Path(folder, "frames.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), 48)
            with self.assertRaises(FileExistsError):
                self.lab.export(folder)
            self.assertEqual(len(Path(folder, "frames.jsonl").read_text().splitlines()), 48)


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.frames = list(fixture_frames())
        self.lab = Lab(":memory:")

    def tearDown(self):
        self.lab.close()

    def test_duplicate_is_ignored_and_out_of_order_is_rejected(self):
        self.lab.create_comparison("25")
        self.assertTrue(self.lab.step(self.frames[1]))
        self.assertFalse(self.lab.step(self.frames[1]))
        with self.assertRaises(ValueError):
            self.lab.step(self.frames[0])
        changed = copy.deepcopy(self.frames[1])
        changed["spot"]["bid"] = "1"
        with self.assertRaises(ValueError):
            self.lab.step(changed)

    def test_invalid_frames_fail_closed(self):
        broken = []
        for path, value in ((("spot", "bid"), "-1"), (("spot", "ask"), "nan"),
                            (("prediction", "ask"), "1.5"), (("spot", "symbol"), "ETH-USD"),
                            (("prediction", "observed_at"), "2030-01-01T00:00:00Z")):
            frame = copy.deepcopy(self.frames[0])
            frame[path[0]][path[1]] = value
            broken.append(frame)
        missing = copy.deepcopy(self.frames[0])
        del missing["prediction"]
        broken.append(missing)
        for frame in broken:
            with self.subTest(frame=frame.get("spot")), self.assertRaises(ValueError):
                validate(frame)

    def test_stale_live_quotes_are_rejected(self):
        frame = copy.deepcopy(self.frames[0])
        frame["source"] = "live"
        frame["spot"]["observed_at"] = "2026-01-05T13:55:00Z"  # five minutes before the frame
        with self.assertRaises(ValueError):
            validate(frame)
        frame["source"] = "fixture"
        validate(frame)

    def test_settlement_must_name_a_closed_contract(self):
        frame = copy.deepcopy(self.frames[0])
        for bad in ({"symbol": frame["prediction"]["symbol"], "result": "yes", "settled_at": frame["timestamp"]},
                    {"symbol": "OTHER", "result": "maybe", "settled_at": frame["timestamp"]},
                    {"symbol": "OTHER", "result": "no", "settled_at": "2030-01-01T00:00:00Z"}):
            frame["settlements"] = [bad]
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(frame)

    def test_pause_all_stops_every_agent(self):
        ids = self.lab.create_comparison("25")
        self.lab.step(self.frames[0])
        self.assertEqual(self.lab.pause_all(), len(ids))
        self.lab.step(self.frames[1])
        for a in self.lab.agents():
            self.assertEqual((a["status"], a["frames"]), ("paused", 1))
        self.assertEqual(self.lab.pause_all(), 0)

    def test_loss_limit_pauses_and_keeps_holdings(self):
        agent = self.lab.create("Tight limit", "prediction", "25", max_loss_pct="1")
        self.lab.set_status(agent, "running")
        for frame in self.frames:
            self.lab.step(frame)
        (a,) = self.lab.agents()
        self.assertEqual(a["status"], "paused")
        self.assertTrue(any("Loss threshold" in r["detail"] for r in self.lab.records(agent)))

    def test_terminated_agent_cannot_restart(self):
        agent = self.lab.create("Done", "crypto", "10")
        self.lab.set_status(agent, "terminated")
        with self.assertRaises(ValueError):
            self.lab.set_status(agent, "running")

    def test_capital_and_limits_are_validated(self):
        for kwargs in ({"capital": "0"}, {"capital": "10.001"}, {"capital": "abc"},
                       {"capital": "10", "max_loss_pct": "0"}, {"capital": "10", "exposure_pct": "150"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.lab.create("x", "crypto", **kwargs)

    def test_operating_cost_is_charged_against_equity(self):
        agent = self.lab.create("Costed", "cash", "10", cost_per_frame="0.01")
        self.lab.set_status(agent, "running")
        for frame in self.frames[:10]:
            self.lab.step(frame)
        (a,) = self.lab.agents()
        self.assertEqual((D(a["operating_cost"]), D(a["equity"])), (D("0.10"), D("9.90")))

    def test_database_survives_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / "lab.sqlite3")
            lab = Lab(path)
            lab.create_comparison("25")
            for frame in self.frames[:5]:
                lab.step(frame)
            before = json.dumps(lab.agents(), sort_keys=True)
            lab.close()
            lab = Lab(path)
            self.assertEqual(json.dumps(lab.agents(), sort_keys=True), before)
            self.assertEqual(lab.last_time("fixture"), self.frames[4]["timestamp"])
            lab.close()


if __name__ == "__main__":
    unittest.main()
