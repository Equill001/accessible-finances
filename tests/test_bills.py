import sqlite3
import unittest
from datetime import date

from finance_lab import bills


class BillTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        bills.setup(self.db)

    def bill(self, **kw):
        base = dict(name="Rent", amount="900", repeat="monthly", due_day=1, created="2026-12-01")
        base.update(kw)
        return bills.add_bill(self.db, **base)

    def test_due_day_31_clamps_to_month_end(self):
        self.bill(name="Phone", due_day=31)
        found = bills.due_dates({"repeat": "monthly", "due_day": 31}, date(2027, 2, 1), date(2027, 4, 30))
        self.assertEqual([d for _, d in found], [date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)])

    def test_leap_year_feb_29_yearly(self):
        bill = {"repeat": "yearly", "due_date": "2028-02-29"}
        self.assertEqual(bills.due_dates(bill, date(2029, 1, 1), date(2029, 12, 31))[0][1], date(2029, 2, 28))

    def test_weekly(self):
        bill = {"repeat": "weekly", "due_day": 4}  # Friday
        found = bills.due_dates(bill, date(2026, 12, 26), date(2027, 1, 9))
        self.assertEqual([d for _, d in found], [date(2027, 1, 1), date(2027, 1, 8)])

    def test_paid_bill_not_listed_when_past(self):
        i = self.bill()
        bills.mark_paid(self.db, i, "2026-12", date(2026, 12, 1))
        past = [x for x in bills.status(self.db, date(2026, 12, 10)) if x["due"] < date(2026, 12, 10)]
        self.assertEqual(past, [])

    def test_overdue_and_summary(self):
        self.bill(name="Electric", amount="94.50", due_day=3)
        text = bills.summary_text(self.db, date(2026, 12, 10))
        self.assertIn("Overdue: Electric, $94.50, was due 7 days ago.", text)
        self.assertIn("0 of 1 paid", text)

    def test_due_tomorrow_wording(self):
        self.bill(name="Internet", amount="60", due_day=11, autopay=True)
        self.assertIn("Due tomorrow: Internet, $60.00, on autopay.", bills.summary_text(self.db, date(2026, 12, 10)))

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.bill(due_day=32)
        with self.assertRaises(ValueError):
            self.bill(amount="abc")
        with self.assertRaises(ValueError):
            self.bill(repeat="daily")

    def test_new_bill_is_not_overdue_for_earlier_months(self):
        self.bill(created="2026-12-05")
        self.assertEqual([x for x in bills.status(self.db, date(2026, 12, 10)) if x["due"] < date(2026, 12, 10)], [])

    def test_empty(self):
        self.assertIn("No bills are tracked", bills.summary_text(self.db, date(2026, 12, 10)))


if __name__ == "__main__":
    unittest.main()
