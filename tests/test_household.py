"""Household statements, benefits check, the consent planner, and briefing notifications."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from decimal import Decimal as D
import hashlib
from pathlib import Path

from finance_lab import briefing, household, planner, recorder
from finance_lab.engine import Lab
from finance_lab.household import Household, parse_money, parse_spoken_amount
from finance_lab.markets import fixture_frames

STATEMENT = """Bank of Example
Account ending 1234
Date,Description,Amount
10/01/2026,SSA TREAS 310 XXSOC SEC,994.00
10/01/2026,RENT PAYMENT OCTOBER,-700.00
10/03/2026,KROGER #123,-54.20
10/03/2026,KROGER #123,-54.20
10/05/2026,NETFLIX.COM,-15.49
10/09/2026,TRANSFER TO SAVINGS,-100.00
11/01/2026,SSA TREAS 310 XXSOC SEC,994.00
11/01/2026,RENT PAYMENT NOVEMBER,-700.00
11/04/2026,KROGER #123,-61.10
11/05/2026,NETFLIX.COM,-15.49
11/06/2026,MYSTERY SHOP,-20.00
not a date,broken row,-1
"""


class FakeAI:
    model = "fake-model"

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def choose(self):
        return self.model

    def chat(self, system, user, json_mode=False):
        self.calls.append((system, user, json_mode))
        return self.reply


class HouseholdTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.csv = Path(self.folder.name) / "statement.csv"
        self.csv.write_text(STATEMENT)
        self.home = Household(":memory:")
        self.addCleanup(self.home.close)

    def test_parsing_money_as_people_write_it(self):
        self.assertEqual(parse_money("$1,234.56"), D("1234.56"))
        self.assertEqual(parse_money("(12.00)"), D("-12.00"))
        self.assertIsNone(parse_money("n/a"))
        for text, value in (("fifty bucks", "50"), ("a hundred", "100"), ("twenty five dollars", "25"),
                            ("2.5k", "2500"), ("$40", "40"), ("two hundred fifty", "250")):
            self.assertEqual(parse_spoken_amount(text), D(value), text)
        self.assertIsNone(parse_spoken_amount("not sure"))

    def test_import_categorizes_keeps_same_day_purchases_and_skips_reimports(self):
        first = self.home.import_csv(self.csv)
        self.assertEqual(first["added"], 11)  # two identical Kroger purchases on one day both count
        self.assertEqual(first["unreadable"], 1)
        self.assertIn("largest money out was $700.00 for RENT PAYMENT", first["message"])
        again = self.home.import_csv(self.csv)
        self.assertEqual((again["added"], again["duplicates"]), (0, 11))
        cats = {r["description"]: r["category"] for r in self.home.db.execute("SELECT * FROM transactions")}
        self.assertEqual(cats["SSA TREAS 310 XXSOC SEC"], "Benefits income")
        self.assertEqual(cats["RENT PAYMENT OCTOBER"], "Housing")
        self.assertEqual(cats["KROGER #123"], "Groceries")
        self.assertEqual(cats["TRANSFER TO SAVINGS"], "Transfers")

    def test_ofx_version_1_and_qfx_import_without_storing_account_numbers(self):
        # Synthetic statement in OFX 1 (SGML) form: leaf tags are not closed.
        sgml = ("OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\n\n<OFX><SIGNONMSGSRSV1><SONRS><FI><ORG>Test Bank"
                "</FI></SONRS></SIGNONMSGSRSV1><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKACCTFROM>"
                "<ACCTID>999988887777</BANKACCTFROM><BANKTRANLIST>"
                "<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261103120000[-5:EST]<TRNAMT>943.00<FITID>A1"
                "<NAME>SSA TREAS 310 XXSOC SEC</STMTTRN>"
                "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261104<TRNAMT>-700.00<FITID>A2"
                "<NAME>RENT PAYMENT<MEMO>October</STMTTRN>"
                "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261105<TRNAMT>-12.50<FITID>A3"
                "<NAME>KROGER #123</STMTTRN>"
                "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261105<TRNAMT>-12.50<FITID>A4"
                "<NAME>KROGER #123</STMTTRN>"
                "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>bad<TRNAMT>-1.00<FITID>A5<NAME>Broken</STMTTRN>"
                "</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>\n")
        qfx = Path(self.folder.name) / "statement.qfx"
        qfx.write_text(sgml)
        first = self.home.import_statement(qfx)
        self.assertEqual((first["added"], first["unreadable"]), (4, 1))
        self.assertIn("largest money out was $700.00 for RENT PAYMENT", first["message"])
        again = self.home.import_statement(qfx)
        self.assertEqual((again["added"], again["duplicates"]), (0, 4))
        rows = list(self.home.db.execute("SELECT * FROM transactions ORDER BY date"))
        self.assertEqual(rows[0]["category"], "Benefits income")
        self.assertEqual(rows[0]["amount"], "943.00")
        self.assertNotIn("999988887777", repr([tuple(r) for r in rows]))

    def test_ofx_version_2_xml_and_csv_still_route_correctly(self):
        xml = ('<?xml version="1.0"?><?OFX OFXHEADER="200" VERSION="220"?><OFX><BANKMSGSRSV1><STMTTRNRS>'
               "<STMTRS><BANKTRANLIST><STMTTRN><DTPOSTED>20261110</DTPOSTED><TRNAMT>-4.25</TRNAMT>"
               "<FITID>X1</FITID><NAME>Caf&amp;eacute; &amp; Bakery</NAME></STMTTRN></BANKTRANLIST>"
               "</STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>")
        path = Path(self.folder.name) / "download.ofx"
        path.write_text(xml)
        result = self.home.import_statement(path, account="Card")
        self.assertEqual(result["added"], 1)
        row = self.home.db.execute("SELECT * FROM transactions").fetchone()
        self.assertEqual((row["date"], row["amount"], row["account"]), ("2026-11-10", "-4.25", "Card"))
        self.assertEqual(row["description"], "Caf&eacute; & Bakery")
        self.assertEqual(self.home.import_statement(self.csv)["added"], 11)
        empty = Path(self.folder.name) / "empty.ofx"
        empty.write_text("<OFX></OFX>")
        with self.assertRaises(ValueError):
            self.home.import_statement(empty)

    def ofx(self, *transactions, head="", name="case.ofx", encoding="utf-8"):
        path = Path(self.folder.name) / name
        path.write_bytes(("OFXHEADER:100\n\n<OFX><STMTRS>" + head + "<BANKTRANLIST>" + "".join(
            "<STMTTRN>" + t + "</STMTTRN>" for t in transactions) + "</BANKTRANLIST></STMTRS></OFX>").encode(encoding))
        return path

    def descriptions(self):
        return [r["description"] for r in self.home.db.execute("SELECT description FROM transactions ORDER BY id")]

    def test_ofx_keeps_unnamed_multiline_and_windows_text(self):
        path = self.ofx("<TRNTYPE>CHECK<DTPOSTED>20261101<TRNAMT>-20.00<FITID>1<CHECKNUM>104",
                        "<TRNTYPE>FEE<DTPOSTED>20261102<TRNAMT>-1,50<FITID>2",
                        "<DTPOSTED>20261103</DTPOSTED><TRNAMT>-3.00</TRNAMT><NAME>\nCoffee\n shop</NAME>",
                        "<DTPOSTED>20261104\n<TRNAMT>-4.00\n<NAME>Café\n", encoding="cp1252")
        self.assertEqual(self.home.import_ofx(path)["added"], 4)
        self.assertEqual(self.descriptions(), ["Check 104", "Fee", "Coffee shop", "Café"])
        self.assertEqual(self.home.db.execute("SELECT amount FROM transactions WHERE description='Fee'").fetchone()[0],
                         "-1.50")

    def test_ofx_bank_id_survives_a_new_payee_name_and_long_ids_stay_apart(self):
        one = "<DTPOSTED>20261101<TRNAMT>-5.00<FITID>%s<NAME>%s"
        self.home.import_ofx(self.ofx(one % ("A", "PENDING SHOP")))
        again = self.home.import_ofx(self.ofx(one % ("A", "Corner Shop")))
        self.assertEqual((again["added"], again["duplicates"]), (0, 1))
        long = self.home.import_ofx(self.ofx(one % ("9" * 90 + "1", "Bus"), one % ("9" * 90 + "2", "Bus")))
        self.assertEqual(long["added"], 2)

    def test_ofx_recognizes_rows_saved_by_the_first_version(self):
        old = hashlib.sha256(json.dumps(["Checking", "2026-11-01", "-5.00", "shop", "fitid", "A"]).encode()).hexdigest()
        self.home.db.execute("INSERT INTO transactions (date, description, amount, category, account, fingerprint, "
                             "imported_at) VALUES ('2026-11-01','Shop','-5.00','Shopping','Checking',?,'x')", (old,))
        again = self.home.import_ofx(self.ofx("<DTPOSTED>20261101<TRNAMT>-5.00<FITID>A<NAME>Shop"))
        self.assertEqual((again["added"], again["duplicates"]), (0, 1))

    def test_switching_between_csv_and_ofx_never_doubles_or_drops_purchases(self):
        line = "11/05/2026,Bus fare,-2.00\n"
        ofx = self.ofx(*("<DTPOSTED>20261105<TRNAMT>-2.00<FITID>%s<NAME>BUS FARE" % i for i in "AB"))
        table = Path(self.folder.name) / "bus.csv"
        table.write_text("Date,Description,Amount\n" + line)
        self.home.import_csv(table)
        self.assertEqual(self.home.import_ofx(ofx)["added"], 1)
        self.assertEqual(self.home.import_ofx(ofx)["added"], 0)
        table.write_text("Date,Description,Amount\n" + line * 3)
        self.assertEqual(self.home.import_csv(table)["added"], 1)
        self.assertEqual(self.home.import_csv(table)["added"], 0)
        self.assertEqual(self.home.import_ofx(ofx)["added"], 0)
        self.home.import_ofx(ofx, "Other")
        table.write_text("Date,Description,Amount\n" + line * 2)
        self.assertEqual(self.home.import_csv(table, "Other")["added"], 0)

    def test_ofx_refuses_files_it_cannot_total_correctly(self):
        good = "<DTPOSTED>20261101<TRNAMT>-5.00<FITID>A<NAME>Shop"
        two = Path(self.folder.name) / "two.ofx"
        two.write_text(self.ofx(good).read_text() + "<CCSTMTRS><BANKTRANLIST></BANKTRANLIST></CCSTMTRS>")
        cases = [(two, "more than one account"), (self.ofx(good, head="<CURDEF>EUR", name="eur.ofx"), "EUR"),
                 (self.ofx(good, good + "<CURRENCY><CURRATE>1.1<CURSYM>CAD</CURRENCY>", name="cad.ofx"), "CAD"),
                 (self.ofx(good, good + "<CORRECTFITID>Z<CORRECTACTION>REPLACE", name="fix.ofx"), "corrections")]
        for path, words in cases:
            with self.assertRaisesRegex(ValueError, words):
                self.home.import_ofx(path)
        self.assertEqual(self.descriptions(), [])
        fine = self.ofx(good + "<ORIGCURRENCY><CURRATE>1.1<CURSYM>CAD</ORIGCURRENCY>", head="<CURDEF>USD", name="ok.ofx")
        self.assertEqual(self.home.import_ofx(fine)["added"], 1)

    def test_monthly_summary_budget_rules_and_recurring(self):
        self.home.import_csv(self.csv)
        self.home.set_budget("Groceries", "100")
        self.home.add_rule("mystery shop", "Gifts")
        text = self.home.summary("2026-10")["text"]
        self.assertIn("October 2026. Money in $994.00. Money out $823.89. Left over $170.11.", text)
        self.assertIn("Transfers, $100.00, are not counted", text)
        self.assertIn("Budget for Groceries: $108.40 of $100.00 used, $8.40 over.", text)
        latest = self.home.summary()
        self.assertEqual(latest["month"], "2026-11")
        self.assertIn("Gifts $20.00", latest["text"])
        self.assertIn("Spending was", latest["text"])
        names = {r["name"] for r in latest["recurring"]}
        self.assertIn("Netflix.Com", names)
        self.assertNotIn("Mystery Shop", names)

    def test_debit_credit_columns_and_spending_positive(self):
        other = Path(self.folder.name) / "card.csv"
        other.write_text("Posted Date,Payee,Debit,Credit\n2026-11-02,SPOTIFY,9.99,\n2026-11-03,PAYMENT THANK YOU,,50.00\n")
        self.home.import_csv(other, "Card")
        amounts = sorted(r["amount"] for r in self.home.db.execute("SELECT amount FROM transactions"))
        self.assertEqual(amounts, ["-9.99", "50.00"])
        flipped = Path(self.folder.name) / "flipped.csv"
        flipped.write_text("Date,Description,Amount\n11/09/2026,COFFEE,4.50\n")
        self.home.import_csv(flipped, "Card", spending_positive=True)
        self.assertEqual(self.home.db.execute("SELECT amount FROM transactions WHERE description='COFFEE'").fetchone()[0],
                         "-4.50")
        bad = Path(self.folder.name) / "bad.csv"
        bad.write_text("Name,Value\nx,1\n")
        with self.assertRaises(ValueError):
            self.home.import_csv(bad)

    def test_benefits_check_uses_2026_figures_and_headroom(self):
        self.assertIn("have not said", self.home.benefits_text())
        self.home.set_profile(ssi=True, countable_resources="1850")
        text = self.home.benefits_text()
        self.assertIn("The resource limit is $2,000.00", text)
        self.assertIn("leaves $150.00 of room", text)
        self.assertIn("close to the limit", text)
        self.assertIn("$994.00 a month", text)
        self.home.set_profile(ssi=False, ssdi=True, blind=True, monthly_work_earnings="1500")
        text = self.home.benefits_text()
        self.assertIn("$2,830.00", text)
        self.assertIn("below the substantial work limit and above the trial work amount", text)
        with self.assertRaises(ValueError):
            self.home.set_profile(ssi="maybe")


class ReadMarketsTests(unittest.TestCase):
    def test_reads_bitcoin_prediction_both_or_neither(self):
        for words, expected in (
                ("I want to invest in Bitcoin", "bitcoin"), ("BTC is my choice", "bitcoin"),
                ("crypto currency", "bitcoin"), ("I want to bet on an event", "prediction"),
                ("Kalshi prediction market", "prediction"), ("contract event", "prediction"),
                ("I want to invest in both Bitcoin and events", "both"),
                ("I want to use both crypto and prediction markets", "both"),
                ("I want to save money", None)):
            with self.subTest(words=words):
                self.assertEqual(planner.read_markets(words), expected)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.home, self.lab = Household(":memory:"), Lab(":memory:")
        self.addCleanup(self.home.close)
        self.addCleanup(self.lab.close)

    def talk(self, *messages, ai=None, mode="off"):
        sid = planner.start(self.home, mode, ai)["id"]
        replies = [planner.say(self.home, sid, m, ai, self.lab) for m in messages]
        return sid, replies

    def test_full_conversation_records_consent_before_start(self):
        sid, replies = self.talk("prediction markets", "I'm nervous", "fifty dollars", "yes", "live", "skip")
        review = replies[-1]
        self.assertTrue(review["ready"])
        for phrase in ("pretend money", "$50.00", "pauses itself", "$45.00", "Command-period",
                       "not known to make money", "background recorder"):
            self.assertIn(phrase, review["reply"])
        self.assertEqual(self.lab.agents(), [])  # nothing starts without the words
        not_yet = planner.say(self.home, sid, "sounds good", None, self.lab)
        self.assertIn("Nothing has started", not_yet["reply"])
        with self.assertRaises(ValueError):
            planner.accept(self.home, self.lab, sid, "yes")
        done = planner.say(self.home, sid, "I understand", None, self.lab)
        agent = self.lab.agents()[0]
        self.assertEqual((agent["cohort"], agent["strategy"], agent["source"], agent["status"]),
                         ("prediction-informed", "fairvalue", "live", "running"))
        self.assertEqual((agent["max_loss_pct"], agent["exposure_pct"], agent["initial"]), ("10", "25", "50"))
        consent = [r for r in self.lab.records(agent["id"]) if r["kind"] == "consent"][0]["data"]
        self.assertIn("pauses itself", consent["consent_text"])
        self.assertEqual(len(consent["consent_sha256"]), 64)
        self.assertTrue(any(t["text"] == "I'm nervous" for t in consent["conversation"]))
        self.assertIn("Started agent", done["reply"])
        with self.assertRaises(ValueError):
            planner.accept(self.home, self.lab, sid, "I understand")  # never twice

    def test_questions_go_back_change_and_start_over(self):
        sid, replies = self.talk("what is a prediction market?", "both", "go back", "bitcoin",
                                 "balanced", "1000000", "100", "20%", "practice", "SSI")
        self.assertIn("yes-or-no questions", replies[0]["reply"])
        self.assertEqual(replies[2]["step"], "markets")
        self.assertIn("did not catch", replies[5]["reply"])  # over the $100,000 practice limit
        self.assertTrue(replies[-1]["ready"])
        self.assertIn("SSI's 2,000 dollar limit", replies[-1]["reply"])
        changed = planner.say(self.home, sid, "change the risk", None, self.lab)
        self.assertEqual(changed["step"], "risk")
        back = planner.say(self.home, sid, "adventurous", None, self.lab)
        self.assertTrue(back["ready"])
        self.assertTrue(self.home.profile()["ssi"])
        restarted = planner.say(self.home, sid, "start over", None, self.lab)
        self.assertEqual(restarted["step"], "markets")

    def test_household_answers_skip_the_benefits_question(self):
        self.home.set_profile(ssdi=True)
        sid, replies = self.talk("both", "careful", "25", "yes", "practice")
        self.assertTrue(replies[-1]["ready"])
        self.assertIn("SSDI", replies[-1]["reply"])

    def test_ai_readings_are_checked_and_pointed_out(self):
        ai = FakeAI('{"risk": "balanced"}')
        sid, replies = self.talk("both", "somewhere around the middle of the road I suppose", ai=ai, mode="auto")
        self.assertIn("balanced", replies[1]["reply"])  # rules read "middle" directly
        ai.reply = '{"risk": "reckless"}'
        sid, replies = self.talk("both", "hmm whatever you think", ai=ai, mode="auto")
        self.assertIn("did not catch", replies[1]["reply"])  # invalid AI value is ignored
        ai.reply = '{"risk": "careful"}'
        sid, replies = self.talk("both", "hmm whatever you think", "25", "yes", "practice", "none", ai=ai, mode="auto")
        self.assertIn("local AI understood that as careful", replies[1]["reply"])
        self.assertIn("The local AI helped read your answer about risk", replies[-1]["reply"])

    def test_ai_answers_are_labelled_and_ai_off_uses_facts(self):
        ai = FakeAI("Costs are the main reason.")
        _, replies = self.talk("why do bots lose money?", ai=ai, mode="auto")
        self.assertIn("came from the local AI, fake-model, and can be wrong", replies[0]["reply"])
        self.assertIn("never promise", ai.calls[-1][0])
        _, replies = self.talk("explain the fees")
        self.assertIn("Kalshi's fee", replies[0]["reply"])

    def test_local_ai_refuses_remote_hosts(self):
        with self.assertRaises(ValueError):
            planner.LocalAI(host="https://example.com")


class BriefingTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.state = Path(self.folder.name) / "recorder"
        self.database = Path(self.folder.name) / "lab.sqlite3"
        self.sent = []

    def run_pass(self, record, hour=1):
        when = datetime(2026, 12, 10, hour, 0, tzinfo=timezone.utc)
        previous = recorder.read_status(self.state)
        status = recorder.record_once(self.database, self.state, record=record,
                                      disk_free=lambda p: 10 ** 12, notifier=self.sent.append)
        return status, previous, when

    def test_failure_alert_once_then_recovery(self):
        def broken(db):
            raise RuntimeError("Network unavailable.")
        briefing.save_settings(self.state, True, 23 if datetime.now().astimezone().hour < 23 else 0)
        for _ in range(4):
            self.run_pass(broken)
        alerts = [m for m in self.sent if "Recorder problem" in m]
        self.assertEqual(len(alerts), 1)
        self.assertIn("Network unavailable", alerts[0])
        self.run_pass(lambda db: "ok")
        self.assertIn("The background recorder is working again.", self.sent)

    def test_notifications_can_be_turned_off(self):
        briefing.save_settings(self.state, False)

        def broken(db):
            raise RuntimeError("down")
        for _ in range(3):
            self.run_pass(broken)
        self.assertEqual(self.sent, [])

    def test_loss_limit_alert_and_daily_briefing(self):
        lab = Lab(str(self.database))
        agent = lab.create("Careful test", "crypto", "25", max_loss_pct="1")
        lab.set_status(agent, "running")
        info = {"installed": True, "paused": False, "status": {}}
        status, previous = {}, {}
        early = datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc).astimezone().replace(hour=1)
        briefing.save_settings(self.state, True, 9)
        self.assertEqual(briefing.after_run(self.state, status, previous, lab, info,
                                            notifier=self.sent.append, now=early), [])
        for frame in fixture_frames():
            lab.step(frame)
        later = early.replace(hour=10)
        sent = briefing.after_run(self.state, dict(status), status, lab, info, notifier=self.sent.append, now=later)
        self.assertTrue(any("reached its loss limit" in m for m in sent), sent)
        self.assertTrue(any("background recorder is on" in m.lower() for m in sent), sent)
        self.assertIn("briefing for", (self.state / "briefing.txt").read_text())
        lab.close()

    def test_briefing_text_is_plain(self):
        lab = Lab(":memory:")
        lab.create_comparison("25", source="fixture", strategy="fairvalue")
        text = briefing.briefing_text(lab.agents(), {"installed": False}, self.state)
        self.assertIn("recorder is off", text)
        self.assertIn("No live agents yet", text)
        self.assertIn("Nothing needs your attention.", text)
        lab.close()


if __name__ == "__main__":
    unittest.main()


class BenefitsReminderTests(unittest.TestCase):
    def test_ssi_reminder_comes_in_the_last_five_days(self):
        from datetime import date
        p = {"ssi": True, "countable_resources": "1850"}
        self.assertIsNone(household.monthly_reminder(p, date(2026, 12, 26)))
        due = household.monthly_reminder(p, date(2026, 12, 27))
        self.assertEqual(due["keys"], ["2027-01-ssi"])
        self.assertIn("in 5 days", due["text"])
        self.assertIn("$150.00 of room", due["text"])
        self.assertIn("tomorrow", household.monthly_reminder(p, date(2027, 2, 28))["text"])
        over = household.monthly_reminder({"ssi": True, "countable_resources": "2100"}, date(2026, 12, 30))
        self.assertIn("$100.00 over the limit", over["text"])

    def test_ssdi_reminder_comes_in_the_first_week_about_last_month(self):
        from datetime import date
        p = {"ssdi": True}
        due = household.monthly_reminder(p, date(2027, 1, 7))
        self.assertEqual(due["keys"], ["2027-01-ssdi"])
        self.assertIn("for December", due["text"])
        self.assertIn("$1,210.00", due["text"])
        self.assertIn("$1,690.00", due["text"])
        self.assertIsNone(household.monthly_reminder(p, date(2027, 1, 8)))
        blind = household.monthly_reminder({"ssdi": True, "blind": True}, date(2027, 1, 2))
        self.assertIn("$2,830.00", blind["text"])
        self.assertIsNone(household.monthly_reminder({}, date(2027, 1, 2)))

    def test_notification_is_sent_once_and_shows_no_amounts(self):
        import tempfile
        from datetime import date
        from finance_lab import briefing
        with tempfile.TemporaryDirectory() as state:
            due = household.monthly_reminder({"ssi": True, "countable_resources": "1850"}, date(2026, 12, 29))
            sent_messages = []
            status, previous = {"outcome": "recorded"}, {}
            briefing.after_run(state, status, previous, None, {}, notifier=sent_messages.append, reminder=due)
            self.assertEqual(sent_messages, [household.REMINDER_NOTICE])
            self.assertNotIn("$", household.REMINDER_NOTICE)
            again = {"outcome": "recorded"}
            briefing.after_run(state, again, status, None, {}, notifier=sent_messages.append, reminder=due)
            self.assertEqual(len(sent_messages), 1)
            later = {"outcome": "recorded"}
            briefing.after_run(state, later, again, None, {}, notifier=sent_messages.append, reminder=None)
            self.assertEqual(later["reminders_sent"], ["2027-01-ssi"])
