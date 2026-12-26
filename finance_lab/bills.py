"""Local bill tracking for the household database: due dates, paid or unpaid, spoken summary.

Standalone module: it takes an open sqlite3 connection (the household database) and creates
its own two tables. Nothing here touches the network, the experiment engine or the recorder.
"""
import calendar
import sqlite3
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

REPEATS = ("once", "weekly", "monthly", "yearly")
SCHEMA = """
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, amount TEXT NOT NULL,
    repeat TEXT NOT NULL, due_day INTEGER, due_date TEXT, category TEXT NOT NULL DEFAULT '',
    autopay INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bill_payments (
    bill_id INTEGER NOT NULL REFERENCES bills(id), period TEXT NOT NULL,
    paid_on TEXT NOT NULL, amount TEXT NOT NULL, PRIMARY KEY (bill_id, period));
"""


def money(value):
    return f"${Decimal(value):,.2f}"


def setup(db):
    db.executescript(SCHEMA)


def _amount(text):
    try:
        value = Decimal(str(text).replace("$", "").replace(",", "").strip()).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError("Enter the bill amount in dollars, for example 94.50.") from None
    if value < 0:
        raise ValueError("A bill amount cannot be negative.")
    return value


def add_bill(db, name, amount, repeat="monthly", due_day=None, due_date=None, category="", autopay=False,
             created=None):
    """``created`` is the first day the bill counts; earlier due dates are never reported as overdue."""
    name = " ".join(str(name).split())
    if not 1 <= len(name) <= 80:
        raise ValueError("Give the bill a name of 1 to 80 characters.")
    if repeat not in REPEATS:
        raise ValueError("Repeat must be once, weekly, monthly or yearly.")
    if repeat == "monthly":
        if due_day is None or not 1 <= int(due_day) <= 31:
            raise ValueError("A monthly bill needs a due day from 1 to 31.")
    elif repeat == "weekly":
        if due_day is None or not 0 <= int(due_day) <= 6:
            raise ValueError("A weekly bill needs a weekday from 0 (Monday) to 6 (Sunday).")
    elif due_date is None:
        raise ValueError("A one-time or yearly bill needs a due date.")
    cursor = db.execute(
        "INSERT INTO bills (name, amount, repeat, due_day, due_date, category, autopay, created) VALUES (?,?,?,?,?,?,?,?)",
        (name, str(_amount(amount)), repeat, None if due_day is None else int(due_day),
         None if due_date is None else date.fromisoformat(str(due_date)).isoformat(),
         category.strip()[:40], int(bool(autopay)),
         date.fromisoformat(str(created)).isoformat() if created else date.today().isoformat()))
    return cursor.lastrowid


def _clamp(year, month, day):
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def due_dates(bill, start, end):
    """Every (period, due date) of the bill with start <= due <= end. Period names the payment slot."""
    out = []
    kind = bill["repeat"]
    if kind == "once":
        due = date.fromisoformat(bill["due_date"])
        if start <= due <= end:
            out.append((due.isoformat(), due))
    elif kind == "yearly":
        base = date.fromisoformat(bill["due_date"])
        for year in range(start.year, end.year + 1):
            due = _clamp(year, base.month, base.day)
            if start <= due <= end and due >= base:
                out.append((f"{year}", due))
    elif kind == "monthly":
        year, month = start.year, start.month
        while (year, month) <= (end.year, end.month):
            due = _clamp(year, month, bill["due_day"])
            if start <= due <= end:
                out.append((f"{year}-{month:02d}", due))
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    else:
        day = start + timedelta(days=(bill["due_day"] - start.weekday()) % 7)
        while day <= end:
            out.append((day.isoformat(), day))
            day += timedelta(days=7)
    return out


def mark_paid(db, bill_id, period, paid_on, amount=None):
    row = db.execute("SELECT amount FROM bills WHERE id=?", (bill_id,)).fetchone()
    if row is None:
        raise ValueError("No bill with that number.")
    paid = _amount(amount if amount is not None else row[0])
    db.execute("INSERT OR REPLACE INTO bill_payments VALUES (?,?,?,?)",
               (bill_id, str(period), date.fromisoformat(str(paid_on)).isoformat(), str(paid)))


def status(db, today, days_ahead=30):
    """Open and recently overdue bills as dicts, soonest first, with paid flag and days until due."""
    cur = db.cursor()
    cur.row_factory = sqlite3.Row
    paid = {(r["bill_id"], r["period"]) for r in cur.execute("SELECT bill_id, period FROM bill_payments")}
    items = []
    for bill in cur.execute("SELECT * FROM bills WHERE active=1").fetchall():
        for period, due in due_dates(bill, today - timedelta(days=45), today + timedelta(days=days_ahead)):
            if due < date.fromisoformat(bill["created"]):
                continue
            is_paid = (bill["id"], period) in paid
            if is_paid and due < today:
                continue
            items.append({"id": bill["id"], "name": bill["name"], "amount": bill["amount"], "period": period,
                          "due": due, "paid": is_paid, "autopay": bool(bill["autopay"]),
                          "days": (due - today).days})
    return sorted(items, key=lambda i: (i["due"], i["name"]))


def summary_text(db, today, days_ahead=30):
    items = status(db, today, days_ahead)
    if not items:
        return "No bills are tracked yet. Add one with household bill add."
    overdue = [i for i in items if not i["paid"] and i["days"] < 0]
    soon = [i for i in items if not i["paid"] and 0 <= i["days"] <= 7]
    month = [i for i in items if i["due"].year == today.year and i["due"].month == today.month]
    lines = []
    if month:
        done = sum(1 for i in month if i["paid"])
        left = sum((Decimal(i["amount"]) for i in month if not i["paid"]), Decimal(0))
        lines.append(f"Bills this month: {done} of {len(month)} paid, {money(left)} still due.")
    for i in overdue:
        lines.append(f"Overdue: {i['name']}, {money(i['amount'])}, was due {abs(i['days'])} "
                     f"{'day' if abs(i['days']) == 1 else 'days'} ago.")
    for i in soon:
        when = "today" if i["days"] == 0 else "tomorrow" if i["days"] == 1 else f"in {i['days']} days"
        lines.append(f"Due {when}: {i['name']}, {money(i['amount'])}" + (", on autopay." if i["autopay"] else "."))
    nxt = next((i for i in items if not i["paid"] and i["days"] > 7), None)
    if nxt and not soon:
        lines.append(f"Next after that: {nxt['name']} on {nxt['due']:%B} {nxt['due'].day}.")
    return " ".join(lines) or "Nothing is due in the next week."
