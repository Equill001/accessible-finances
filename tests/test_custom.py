"""Strategies described in words become checked rules, are read back, tested and started with consent."""
import json
import tempfile
import unittest
from pathlib import Path

from finance_lab import custom
from finance_lab.engine import Lab, check_rules, custom_rule
from finance_lab.markets import fixture_frames


class FakeAI:
    def __init__(self, reply):
        self.reply = reply

    def choose(self):
        return "fake"

    def chat(self, system, user, json_mode=False):
        return self.reply


class ReadingTests(unittest.TestCase):
    def kinds(self, words):
        spec, questions = custom.read_words(words)
        self.assertIsNotNone(spec, questions)
        return spec["market"], [(c["kind"], c["value"]) for c in spec["buy"]], [(c["kind"], c["value"]) for c in spec["sell"]]

    def test_contract_strategy(self):
        market, buy, sell = self.kinds("Buy a Kalshi contract when the price is below 30 cents and more than "
                                       "20 minutes are left. Sell at a 10 cent profit or a 15 cent loss.")
        self.assertEqual(market, "prediction")
        self.assertEqual(sorted(buy), [("minutes_left_above", 20), ("price_below", 30)])
        self.assertEqual(sell, [("profit_cents", 10), ("loss_cents", 15)])

    def test_number_words_and_hold_to_settlement(self):
        market, buy, sell = self.kinds("Buy the contract when it's under twenty cents in the last 30 minutes, "
                                       "hold until it settles")
        self.assertEqual(sorted(buy), [("minutes_left_below", 30), ("price_below", 20)])
        self.assertEqual(sell, [])

    def test_bitcoin_strategy_and_it_means_bitcoin(self):
        market, buy, sell = self.kinds("Buy Bitcoin when it drops 2 percent. Sell at a 3% profit or a 2% loss.")
        self.assertEqual((market, buy), ("spot", [("btc_down_pct", 2)]))
        self.assertEqual(sell, [("profit_pct", 3), ("loss_pct", 2)])

    def test_fair_value_edge(self):
        market, buy, sell = self.kinds("Buy kalshi yes when the fair value is higher than the price by 5 cents")
        self.assertEqual(buy, [("edge_above", 5)])

    def test_vague_words_get_questions_not_guesses(self):
        spec, questions = custom.read_words("buy when it's cheap")
        self.assertIsNone(spec)
        self.assertTrue(any("Kalshi" in q for q in questions))
        self.assertTrue(any("numbers" in q for q in questions))
        spec, questions = custom.read_words("Buy Bitcoin when it falls 1 percent")
        self.assertIsNone(spec)
        self.assertIn("When should it sell the Bitcoin", questions[0])

    def test_reading_back_is_the_labs_own_words(self):
        result = custom.understand("Buy a Kalshi contract under 30 cents. Sell at a 10 cent profit.")
        self.assertTrue(result["ready"])
        self.assertIn("its price is below 30 cents", result["text"])
        self.assertIn("10 cents more than you paid", result["text"])
        self.assertIn("did not understand it and will not use it", result["text"])


class CheckTests(unittest.TestCase):
    def test_out_of_range_and_mismatched_conditions_are_refused(self):
        bad = [
            {"market": "prediction", "buy": [{"kind": "price_below", "value": 150}]},
            {"market": "prediction", "buy": []},
            {"market": "spot", "buy": [{"kind": "price_below", "value": 30}]},
            {"market": "prediction", "buy": [{"kind": "price_below", "value": 30}], "sell": [{"kind": "profit_pct", "value": 5}]},
            {"market": "prediction", "buy": [{"kind": "run_python", "value": 1}]},
            {"market": "stocks", "buy": [{"kind": "price_below", "value": 30}]},
        ]
        for spec in bad:
            with self.assertRaises(ValueError):
                check_rules(spec)
        self.assertEqual(check_rules({"market": "prediction", "buy": [{"kind": "btc_up_pct", "value": 1}]}),
                         "prediction-informed")

    def test_local_ai_reading_is_checked_like_any_other(self):
        good = FakeAI(json.dumps({"market": "prediction", "buy": [{"kind": "price_below", "value": 25}], "sell": []}))
        result = custom.understand("purchase bargains on the event exchange", good)
        self.assertTrue(result["ready"])
        self.assertEqual(result["spec"]["read_by"], "local AI")
        self.assertIn("AI can misread", result["text"])
        bad = FakeAI(json.dumps({"market": "prediction", "buy": [{"kind": "price_below", "value": 500}]}))
        self.assertFalse(custom.understand("purchase bargains on the event exchange", bad)["ready"])
        nonsense = FakeAI("not json")
        self.assertFalse(custom.understand("purchase bargains on the event exchange", nonsense)["ready"])


class RuleTests(unittest.TestCase):
    def context(self, rules, held=(), positions=None):
        return {"rules": rules, "notes": {}, "time": "2026-01-05T14:00:00.000000Z", "history": [],
                "held": set(held), "positions": positions or {}, "seed": 1}

    def test_buys_on_all_conditions_and_sells_on_any(self):
        rules = {"market": "prediction", "buy": [{"kind": "price_below", "value": 30},
                                                {"kind": "minutes_left_above", "value": 20}],
                 "sell": [{"kind": "profit_cents", "value": 10}]}
        quote = {"symbol": "X", "bid": "0.24", "ask": "0.26", "mid": "0.25",
                 "closes_at": "2026-01-05T15:00:00.000000Z", "strike": "60000"}
        self.assertEqual(custom_rule({"prediction": quote}, {}, ("prediction",), self.context(rules)),
                         {"prediction": "buy"})
        late = {**quote, "closes_at": "2026-01-05T14:10:00.000000Z"}
        self.assertEqual(custom_rule({"prediction": late}, {}, ("prediction",), self.context(rules)), {})
        position = {"X": {"basis": "2.60", "quantity": "10"}}  # 26 cents each, fees included
        risen = {**quote, "bid": "0.37", "ask": "0.39"}
        self.assertEqual(custom_rule({"prediction": risen}, {}, ("prediction",), self.context(rules, {"X"}, position)),
                         {"prediction": "sell"})
        flat = {**quote, "bid": "0.30", "ask": "0.32"}
        self.assertEqual(custom_rule({"prediction": flat}, {}, ("prediction",), self.context(rules, {"X"}, position)), {})


class RunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_practice_test_compares_with_control_and_cash_and_counts_ideas(self):
        spec, _ = custom.read_words("Buy a Kalshi contract when the price is below 30 cents. Sell at a 10 cent profit.")
        database = self.root / "lab.sqlite3"
        first = custom.test_strategy(spec, database, exposure_pct=25, max_loss_pct=10)
        self.assertTrue(first["practice"])
        self.assertIn("practice data", first["text"])
        self.assertIn("coin-flip control", first["text"])
        self.assertIn("idea number 1", first["text"])
        second = custom.test_strategy(spec, database)
        self.assertEqual(second["tries"], 2)
        self.assertEqual(len((self.root / custom.TRIES_NAME).read_text().splitlines()), 2)

    def test_recorded_live_prices_are_used_once_there_are_enough(self):
        database = self.root / "lab.sqlite3"
        lab = Lab(str(database))
        for frame in fixture_frames():
            lab.step({**frame, "source": "live"})
        lab.close()
        spec, _ = custom.read_words("Buy a Kalshi contract when the price is below 30 cents.")
        custom.MIN_RECORDED, saved = 10, custom.MIN_RECORDED
        try:
            result = custom.test_strategy(spec, database)
        finally:
            custom.MIN_RECORDED = saved
        self.assertFalse(result["practice"])
        self.assertIn("recorded live observations", result["text"])

    def test_start_needs_consent_and_records_it(self):
        lab = Lab(":memory:")
        spec, _ = custom.read_words("Buy a Kalshi contract when the price is below 30 cents.")
        with self.assertRaises(ValueError):
            custom.start_strategy(lab, spec, name="cheap", consent="ok")
        self.assertEqual(lab.agents(), [])
        result = custom.start_strategy(lab, spec, name="cheap", consent="Yes, I understand", exposure_pct=25)
        agents = lab.agents()
        self.assertEqual([a["strategy"] for a in agents], ["custom", "random", "cash"])
        self.assertTrue(all(a["source"] == "live" and a["status"] == "running" for a in agents))
        self.assertEqual(len({a["comparison"] for a in agents}), 1)
        consent = [r for r in lab.records(result["agents"][0]) if r["detail"] == "Owner consent recorded."]
        self.assertEqual(len(consent), 1)
        self.assertIn("below 30 cents", consent[0]["data"]["reading"])
        with self.assertRaises(ValueError):  # custom agents cannot be made without checked rules
            lab.create("sneaky", "prediction", "25", strategy="custom")
        lab.export(self.root / "export")
        self.assertIn("Your strategy: cheap", (self.root / "export" / "agents.csv").read_text())
        lab.close()


if __name__ == "__main__":
    unittest.main()
