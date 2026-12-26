"""Household finances: bank statement import, monthly summaries, budgets and a benefits check.

Everything stays in a separate local database (never in experiment exports). Nothing here
connects to a bank: statements are CSV files the owner downloads and chooses to import.
Benefit figures are general information with their source and year, not legal advice.
"""
from collections import Counter
import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import html
import io
import json
from pathlib import Path
import re
import sqlite3

BASE = Path.home() / "Library/Application Support/Accessible Finances"
DEFAULT_PATH = BASE / "Household/household.sqlite3"
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 100_000
CENT = Decimal("0.01")

# 2026 figures, checked 2026-12-10 against SSA's 2026 COLA fact sheet, the Red Book
# "What's New in 2026" page and SSA's 2026 ABLE spotlight. Update each January.
RULES = {
    "year": 2026,
    "ssi_resource_limit": Decimal("2000"), "ssi_resource_limit_couple": Decimal("3000"),
    "ssi_federal_rate": Decimal("994"), "ssi_federal_rate_couple": Decimal("1491"),
    "sga": Decimal("1690"), "sga_blind": Decimal("2830"), "trial_work_month": Decimal("1210"),
    "able_contribution_limit": Decimal("20000"), "able_ssi_exclusion": Decimal("100000"),
    "able_onset_age": 46,
    "sources": ["ssa.gov/news/en/cola/factsheets/2026.html", "ssa.gov/redbook/newfor2026.htm",
                "ssa.gov/ssi/spotlights/spot-able.html"],
}

PROFILE_FLAGS = ("ssi", "ssdi", "medicaid", "able", "couple", "blind")
PROFILE_MONEY = ("countable_resources", "able_balance", "monthly_work_earnings")

# Built-in categories, matched in order on the lower-cased description. Owner rules come first.
BUILT_IN = [
    ("Benefits income", r"ssa treas|soc sec|ssi treas|supp sec|social security|va benefit|treas 310", "in"),
    ("Work income", r"payroll|direct dep|salary|paycheck|wages", "in"),
    ("Transfers", r"transfer|xfer|zelle|venmo|cash app|cashapp|paypal|apple cash", None),
    ("Housing", r"\brent\b|mortgage|apartment|property mgmt|landlord|hoa\b", "out"),
    ("Utilities", r"electric|energy|water|sewer|gas co|natural gas|comcast|xfinity|spectrum|internet|verizon|at&t|att\b|t-mobile|tmobile|cricket|phone", "out"),
    ("Groceries", r"grocery|kroger|aldi|safeway|whole foods|trader joe|publix|h-e-b|\bheb\b|wegmans|food lion|meijer|instacart|costco|sam's club", "out"),
    ("Dining", r"restaurant|mcdonald|starbucks|coffee|doordash|uber eats|ubereats|grubhub|pizza|taco|burger|chipotle|cafe|subway", "out"),
    ("Transport", r"\buber\b|\blyft\b|shell|exxon|chevron|\bbp\b|fuel|gasoline|transit|metro|parking|paratransit|bus pass", "out"),
    ("Health", r"pharmacy|\bcvs\b|walgreens|rite aid|medical|dental|doctor|clinic|hospital|vision|optometr", "out"),
    ("Subscriptions", r"netflix|spotify|hulu|disney|apple\.com/bill|apple services|youtube premium|audible|prime video|amazon prime|subscription|patreon", "out"),
    ("Insurance", r"insurance|geico|progressive|state farm|allstate", "out"),
    ("Fees and interest", r"\bfee\b|overdraft|interest charge|finance charge|late charge|atm fee", "out"),
    ("Shopping", r"amazon|amzn|target|walmart|best buy|ebay|etsy", "out"),
    ("Refunds", r"refund|return credit|reversal", "in"),
]

DATE_HEADERS = ("date", "transaction date", "posted date", "posting date", "trans. date", "post date")
DESCRIPTION_HEADERS = ("description", "memo", "payee", "name", "details", "transaction description",
                       "original description", "merchant")
AMOUNT_HEADERS = ("amount", "transaction amount", "amount (usd)")
DEBIT_HEADERS = ("debit", "withdrawal", "withdrawals", "money out", "debit amount", "paid out")
CREDIT_HEADERS = ("credit", "deposit", "deposits", "money in", "credit amount", "paid in")
DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%m-%d-%Y", "%d %b %Y", "%b %d, %Y", "%Y/%m/%d")

NUMBER_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
                "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def money(value):
    value = Decimal(value)
    return ("-" if value < 0 else "") + f"${abs(value):,.2f}"


def parse_money(text):
    """Dollar amounts as people write them: $1,234.56, (12.00), -5, 12.5 CR. None if unreadable."""
    raw = str(text or "").strip()
    if not raw:
        return None
    negative = raw.startswith("(") and raw.endswith(")") or raw.startswith("-") or raw.endswith("-")
    if re.search(r"\b(dr|debit)\b", raw, re.I):
        negative = True
    cleaned = re.sub(r"[^\d.]", "", raw)
    if not cleaned or cleaned.count(".") > 1:
        return None
    try:
        value = Decimal(cleaned).quantize(CENT)
    except InvalidOperation:
        return None
    return -value if negative else value


def parse_spoken_amount(text):
    """A positive amount from conversation: '$50', '1,000', '2.5k', 'fifty', 'a hundred', 'twenty five'."""
    lowered = text.lower().replace(",", "")
    found = re.search(r"\$?\s*(\d+(?:\.\d+)?)\s*(k|thousand|hundred)?\b", lowered)
    if found:
        value = Decimal(found.group(1))
        scale = {"k": 1000, "thousand": 1000, "hundred": 100}.get(found.group(2) or "", 1)
        return (value * scale).quantize(CENT)
    total, current, seen = 0, 0, False
    for word in re.findall(r"[a-z]+", lowered.replace("-", " ")):
        if word in NUMBER_WORDS:
            current += NUMBER_WORDS[word]
            seen = True
        elif word == "a" and not seen:
            current = current or 1
        elif word == "hundred":
            current = (current or 1) * 100
            seen = True
        elif word == "thousand":
            total += (current or 1) * 1000
            current, seen = 0, True
        elif word in ("and", "dollars", "dollar", "bucks"):
            continue
        elif seen:
            break
        else:
            current = 0
    return Decimal(total + current).quantize(CENT) if seen and total + current > 0 else None


def parse_date(text):
    raw = str(text or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def normalize(description):
    words = re.sub(r"[#*\d]+", " ", description.lower())
    words = re.sub(r"[^a-z&' .-]+", " ", words).split()
    return " ".join(words[:3])


def month_name(key):
    return datetime.strptime(key + "-01", "%Y-%m-%d").strftime("%B %Y")


class Household:
    def __init__(self, path=DEFAULT_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY, date TEXT NOT NULL, description TEXT NOT NULL,
                amount TEXT NOT NULL, category TEXT NOT NULL, account TEXT NOT NULL,
                fingerprint TEXT NOT NULL UNIQUE, imported_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS transactions_date ON transactions(date);
            CREATE TABLE IF NOT EXISTS rules (pattern TEXT PRIMARY KEY, category TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS budgets (category TEXT PRIMARY KEY, monthly_limit TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS planner (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, updated TEXT NOT NULL, state TEXT NOT NULL);
        """)

    def close(self):
        self.db.close()

    # --- Categories ---------------------------------------------------------------

    def categorize(self, description, amount):
        lowered = description.lower()
        for row in self.db.execute("SELECT pattern, category FROM rules ORDER BY length(pattern) DESC"):
            if row["pattern"] in lowered:
                return row["category"]
        for category, pattern, direction in BUILT_IN:
            if direction == "in" and amount <= 0 or direction == "out" and amount >= 0:
                continue
            if re.search(pattern, lowered):
                return category
        return "Other income" if amount > 0 else "Other spending"

    def add_rule(self, pattern, category):
        pattern, category = pattern.strip().lower(), category.strip()
        if not 2 <= len(pattern) <= 60 or not 1 <= len(category) <= 40 or not category.isprintable():
            raise ValueError("Use 2 to 60 characters to match and a category name of up to 40 characters.")
        with self.db:
            self.db.execute("INSERT INTO rules VALUES(?,?) ON CONFLICT(pattern) DO UPDATE SET category=excluded.category",
                            (pattern, category))
            changed = 0
            for row in self.db.execute("SELECT id, description, amount FROM transactions").fetchall():
                if pattern in row["description"].lower():
                    changed += self.db.execute("UPDATE transactions SET category=? WHERE id=?",
                                               (category, row["id"])).rowcount
        return f"Transactions containing “{pattern}” are now {category}. {changed} existing transactions updated."

    def set_budget(self, category, limit):
        amount = parse_money(limit)
        if amount is None or amount < 0:
            raise ValueError("Enter a monthly budget in dollars, for example 350.")
        with self.db:
            if amount == 0:
                self.db.execute("DELETE FROM budgets WHERE category=?", (category,))
                return f"Removed the budget for {category}."
            self.db.execute("INSERT INTO budgets VALUES(?,?) ON CONFLICT(category) DO UPDATE SET monthly_limit=excluded.monthly_limit",
                            (category, str(amount)))
        return f"Monthly budget for {category} set to {money(amount)}."

    # --- Import ---------------------------------------------------------------------

    def import_csv(self, path, account="Checking", spending_positive=False):
        path = Path(path)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is larger than 20 MB. Export a shorter date range from your bank.")
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
        account = (account or "Checking").strip()[:40] or "Checking"
        rows = list(csv.reader(io.StringIO(text)))
        header_at = next((i for i, row in enumerate(rows[:20])
                          if any(cell.strip().lower() in DATE_HEADERS for cell in row)), None)
        if header_at is None:
            raise ValueError("No Date column was found. Export the statement from your bank as CSV, with column headings.")
        header = [cell.strip().lower() for cell in rows[header_at]]

        def column(names):
            return next((header.index(n) for n in names if n in header), None)

        when, what = column(DATE_HEADERS), column(DESCRIPTION_HEADERS)
        amount_col, debit_col, credit_col = column(AMOUNT_HEADERS), column(DEBIT_HEADERS), column(CREDIT_HEADERS)
        if what is None or (amount_col is None and debit_col is None and credit_col is None):
            raise ValueError("The statement needs a description column and an amount, or debit and credit, columns.")
        body = rows[header_at + 1:]
        if len(body) > MAX_ROWS:
            raise ValueError("That statement has more than 100,000 rows. Export a shorter date range.")
        unreadable = 0
        seen = {}
        stored = self._stored_counts(account)
        stamp = datetime.now().isoformat(timespec="seconds")
        parsed = []
        for row in body:
            if not any(cell.strip() for cell in row):
                continue
            cell = lambda i: row[i] if i is not None and i < len(row) else ""
            day = parse_date(cell(when))
            description = " ".join(cell(what).split())[:200]
            if amount_col is not None:
                amount = parse_money(cell(amount_col))
                if amount is not None and spending_positive:
                    amount = -amount
            else:
                debit, credit = parse_money(cell(debit_col)) or Decimal(0), parse_money(cell(credit_col)) or Decimal(0)
                amount = abs(credit) - abs(debit) if (cell(debit_col).strip() or cell(credit_col).strip()) else None
            if day is None or amount is None or not description:
                unreadable += 1
                continue
            key = (account, day.isoformat(), str(amount), description.lower())
            seen[key] = seen.get(key, 0) + 1  # identical purchases on one day are kept apart
            fingerprint = None if seen[key] <= stored[key] else self._fingerprint(*key, seen[key])
            parsed.append((day.isoformat(), description, str(amount), self.categorize(description, amount),
                           account, fingerprint, stamp))
        return self._store(parsed, unreadable, account)

    @staticmethod
    def _fingerprint(*identity):
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    def _stored_counts(self, account):
        """How many saved transactions share each account, date, amount and description."""
        return Counter((account, row["date"], row["amount"], row["description"].lower()) for row in self.db.execute(
            "SELECT date, amount, description FROM transactions WHERE account=?", (account,)))

    def _store(self, parsed, unreadable, account):
        """Save new transactions. A fingerprint of None marks one that is already saved."""
        added = duplicates = 0
        with self.db:
            for values in parsed:
                if values[5] is None:
                    duplicates += 1
                    continue
                cursor = self.db.execute("""INSERT OR IGNORE INTO transactions
                    (date, description, amount, category, account, fingerprint, imported_at)
                    VALUES (?,?,?,?,?,?,?)""", values)
                if cursor.rowcount:
                    added += 1
                else:
                    duplicates += 1
        return self._import_report(parsed, added, duplicates, unreadable, account)

    def import_statement(self, path, account="Checking", spending_positive=False):
        """Import a CSV, OFX or QFX statement, chosen by the file's contents."""
        path = Path(path)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is larger than 20 MB. Export a shorter date range from your bank.")
        head = path.read_bytes()[:4096].decode("latin-1").upper()
        if "OFXHEADER" in head or "<OFX>" in head or path.suffix.lower() in (".ofx", ".qfx"):
            return self.import_ofx(path, account)
        return self.import_csv(path, account, spending_positive)

    def import_ofx(self, path, account="Checking"):
        """Read an OFX or QFX (Quicken) statement, version 1 (SGML) or 2 (XML).

        Only the transaction list is read. Account numbers and sign-on details in the
        file are ignored and never stored. OFX amounts are already signed: money out is negative.
        Files this reader cannot total correctly (several accounts, another currency, or bank
        corrections) are refused before anything is saved.
        """
        path = Path(path)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("That file is larger than 20 MB. Export a shorter date range from your bank.")
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:  # OFX 1 files are often Windows-1252
            text = data.decode("cp1252", errors="replace")
        account = (account or "Checking").strip()[:40] or "Checking"
        blocks = re.findall(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>|$)", text,
                            flags=re.IGNORECASE | re.DOTALL)
        if not blocks:
            raise ValueError("No transactions were found in that OFX or QFX file. "
                             "Download the statement again from your bank as Quicken or OFX.")
        if len(blocks) > MAX_ROWS:
            raise ValueError("That statement has more than 100,000 rows. Export a shorter date range.")

        def field(block, name):
            match = re.search(r"<%s>([^<]*)(</%s>)?" % (name, name), block, flags=re.IGNORECASE)
            if not match:
                return ""
            # An unclosed OFX 1 value ends at the line break. A closed XML value may span lines.
            value = match.group(1) if match.group(2) else match.group(1).split("\n")[0]
            return html.unescape(value.strip())

        if len(re.findall(r"<(?:CC)?STMTRS>", text, flags=re.IGNORECASE)) > 1:
            raise ValueError("That file holds more than one account. Nothing was imported. "
                             "Download each account separately, then import each file.")
        currencies = re.findall(r"<CURDEF>\s*([A-Za-z]{3})", text, flags=re.IGNORECASE)
        currencies += re.findall(r"<CURRENCY>.*?<CURSYM>\s*([A-Za-z]{3})", text, flags=re.IGNORECASE | re.DOTALL)
        foreign = sorted({c.upper() for c in currencies} - {"USD"})
        if foreign:
            raise ValueError(f"That statement uses {', '.join(foreign)}, and totals here are in US dollars. "
                             "Nothing was imported.")
        if any(field(block, "CORRECTFITID") for block in blocks):
            raise ValueError("That statement contains bank corrections to earlier transactions, which cannot be "
                             "applied yet. Nothing was imported. Download the same dates as CSV instead.")

        unreadable = 0
        seen = {}
        stored = self._stored_counts(account)
        saved = {row[0] for row in self.db.execute("SELECT fingerprint FROM transactions WHERE account=?", (account,))}
        stamp = datetime.now().isoformat(timespec="seconds")
        parsed = []
        for block in blocks:
            try:
                day = datetime.strptime(field(block, "DTPOSTED")[:8], "%Y%m%d").date()
            except ValueError:
                day = None
            amount_text = field(block, "TRNAMT")
            if "." not in amount_text:
                amount_text = amount_text.replace(",", ".")  # OFX allows a comma as the decimal mark
            amount = parse_money(amount_text)
            if day is None or amount is None:
                unreadable += 1
                continue
            check = field(block, "CHECKNUM")
            description = " ".join((field(block, "NAME") or field(block, "MEMO") or (f"Check {check}" if check else "")
                                    or field(block, "TRNTYPE").capitalize() or "No description").split())[:200]
            key = (account, day.isoformat(), str(amount), description.lower())
            seen[key] = seen.get(key, 0) + 1
            bank_id = field(block, "FITID")
            if bank_id:
                # The payee name is left out: banks change it. Date and amount stay in, because
                # some banks reuse an ID, and a real transaction must not be dropped.
                fingerprint = self._fingerprint(account, "fitid", bank_id, day.isoformat(), str(amount))
                first_version = self._fingerprint(*key, "fitid", bank_id[:80])
                if first_version in saved or self._fingerprint(*key, seen[key]) in saved:
                    fingerprint = None  # already saved, by the first OFX reader or from a CSV file
            else:
                fingerprint = None if seen[key] <= stored[key] else self._fingerprint(*key, seen[key])
            parsed.append((day.isoformat(), description, str(amount), self.categorize(description, amount),
                           account, fingerprint, stamp))
        return self._store(parsed, unreadable, account)

    def _import_report(self, parsed, added, duplicates, unreadable, account):
        if not parsed:
            raise ValueError(f"No readable transactions were found. {unreadable} rows could not be read.")
        days = sorted(p[0] for p in parsed)
        spending = [p for p in parsed if Decimal(p[2]) < 0]
        income = [p for p in parsed if Decimal(p[2]) > 0]
        parts = [f"Imported {added} new transactions into {account}, from {days[0]} to {days[-1]}."]
        if duplicates:
            parts.append(f"{duplicates} were already imported and were skipped.")
        if unreadable:
            parts.append(f"{unreadable} rows could not be read and were skipped.")
        if spending:
            biggest = min(spending, key=lambda p: Decimal(p[2]))
            parts.append(f"Please check the signs: the largest money out was {money(-Decimal(biggest[2]))} "
                         f"for {biggest[1]}.")
        if income:
            biggest = max(income, key=lambda p: Decimal(p[2]))
            parts.append(f"The largest money in was {money(biggest[2])} from {biggest[1]}.")
        parts.append("If those are backwards, import again with Spending Shown as Positive.")
        return {"message": " ".join(parts), "added": added, "duplicates": duplicates, "unreadable": unreadable}

    # --- Summaries ------------------------------------------------------------------

    def months(self):
        return [row[0] for row in self.db.execute(
            "SELECT DISTINCT substr(date,1,7) FROM transactions ORDER BY 1")]

    def summary(self, month=None):
        months = self.months()
        if not months:
            return {"month": None, "months": [], "text": (
                "No bank statements imported yet. Download a CSV statement from your bank's website, "
                "then choose Import Bank Statement. Everything stays on this Mac.")}
        month = month or months[-1]
        if month not in months:
            raise ValueError(f"No transactions in {month}. Months available: {', '.join(months)}.")
        rows = self.db.execute("SELECT * FROM transactions WHERE substr(date,1,7)=? ORDER BY date", (month,)).fetchall()
        money_in = sum((Decimal(r["amount"]) for r in rows
                        if Decimal(r["amount"]) > 0 and r["category"] != "Transfers"), Decimal(0))
        money_out = -sum((Decimal(r["amount"]) for r in rows
                          if Decimal(r["amount"]) < 0 and r["category"] != "Transfers"), Decimal(0))
        transfers = sum((abs(Decimal(r["amount"])) for r in rows if r["category"] == "Transfers"), Decimal(0))
        categories = {}
        for r in rows:
            if Decimal(r["amount"]) < 0 and r["category"] != "Transfers":
                categories[r["category"]] = categories.get(r["category"], Decimal(0)) - Decimal(r["amount"])
        left = money_in - money_out
        lines = [f"{month_name(month)}. Money in {money(money_in)}. Money out {money(money_out)}. "
                 + (f"Left over {money(left)}." if left >= 0 else f"Spent {money(-left)} more than came in.")]
        benefits = sum((Decimal(r["amount"]) for r in rows if r["category"] == "Benefits income"), Decimal(0))
        if benefits:
            lines.append(f"Benefit payments received: {money(benefits)}.")
        if transfers:
            lines.append(f"Transfers, {money(transfers)}, are not counted as income or spending.")
        if categories:
            ranked = sorted(categories.items(), key=lambda kv: -kv[1])
            lines.append("Spending by category, largest first: "
                         + "; ".join(f"{name} {money(total)}" for name, total in ranked) + ".")
        budgets = {r["category"]: Decimal(r["monthly_limit"]) for r in self.db.execute("SELECT * FROM budgets")}
        for name, limit in sorted(budgets.items()):
            used = categories.get(name, Decimal(0))
            lines.append(f"Budget for {name}: {money(used)} of {money(limit)} used, "
                         + (f"{money(limit - used)} left." if used <= limit else f"{money(used - limit)} over."))
        previous = months[months.index(month) - 1] if months.index(month) else None
        if previous:
            before = -sum((Decimal(r["amount"]) for r in self.db.execute(
                "SELECT amount FROM transactions WHERE substr(date,1,7)=? AND category!='Transfers' AND CAST(amount AS REAL)<0",
                (previous,))), Decimal(0))
            change = money_out - before
            if change:
                lines.append(f"Spending was {money(abs(change))} {'higher' if change > 0 else 'lower'} than {month_name(previous)}.")
        recurring = self.recurring()
        if recurring:
            lines.append("Charges that repeat each month: " + "; ".join(
                f"{r['name']} about {money(r['typical'])}" for r in recurring[:12]) + ".")
        return {"month": month, "months": months, "money_in": str(money_in), "money_out": str(money_out),
                "left_over": str(left), "categories": {k: str(v) for k, v in categories.items()},
                "recurring": recurring, "text": "\n".join(lines)}

    def recurring(self):
        groups = {}
        for r in self.db.execute("SELECT date, description, amount, category FROM transactions "
                                 "WHERE CAST(amount AS REAL) < 0 AND category != 'Transfers'"):
            groups.setdefault(normalize(r["description"]), []).append((r["date"][:7], -Decimal(r["amount"])))
        found = []
        for name, items in groups.items():
            months = {m for m, _ in items}
            if not name or len(months) < 2:
                continue
            amounts = sorted(a for _, a in items)
            typical = amounts[len(amounts) // 2]
            if typical and all(abs(a - typical) <= typical * Decimal("0.2") for a in amounts) and len(items) <= len(months) + 1:
                found.append({"name": name.title(), "typical": str(typical), "months": len(months)})
        return sorted(found, key=lambda r: -Decimal(r["typical"]))

    # --- Benefits -------------------------------------------------------------------

    def profile(self):
        values = {row["key"]: row["value"] for row in self.db.execute("SELECT key, value FROM profile")}
        result = {flag: values.get(flag) == "yes" for flag in PROFILE_FLAGS}
        for key in PROFILE_MONEY:
            result[key] = values.get(key)
        result["answered"] = "answered" in values
        return result

    def set_profile(self, **changes):
        with self.db:
            for key, value in changes.items():
                if key in PROFILE_FLAGS:
                    if not isinstance(value, bool):
                        raise ValueError(f"{key} must be yes or no.")
                    stored = "yes" if value else "no"
                elif key in PROFILE_MONEY:
                    if value in (None, ""):
                        self.db.execute("DELETE FROM profile WHERE key=?", (key,))
                        continue
                    amount = parse_money(value)
                    if amount is None or amount < 0:
                        raise ValueError(f"Enter {key.replace('_', ' ')} as a dollar amount.")
                    stored = str(amount)
                else:
                    raise ValueError(f"Unknown benefits setting {key}.")
                self.db.execute("INSERT INTO profile VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (key, stored))
            self.db.execute("INSERT OR REPLACE INTO profile VALUES('answered','yes')")
        return "Benefits settings saved on this Mac."

    def benefits_text(self, today=None):
        """The benefits check, with any monthly reminder due today read first."""
        from datetime import date
        due = monthly_reminder(self.profile(), today or date.today())
        text = benefits_text(self.profile())
        return ("Due now. " + due["text"] + "\n\n" + text) if due else text

    def reminder(self, today=None):
        from datetime import date
        due = monthly_reminder(self.profile(), today or date.today())
        return due or {"keys": [], "text": "No benefits reminder is due today. SSI reminders come in the last "
                                            "five days of a month, and SSDI reminders in the first week."}


REMINDER_NOTICE = ("Your monthly benefits check is ready. Open Household with Shift-Command-H, "
                   "or press Shift-Command-B to hear it.")  # no amounts: notifications can show on a locked screen


def monthly_reminder(p, today):
    """Benefits reminders due on ``today`` (a date). Returns {"keys": [...], "text": ...} or None.

    SSI counts what a person owns on the first day of each month, so its reminder comes in the last
    five days before the first. SSDI is affected by work earnings, not savings, so its reminder comes
    in the first week of a month and asks about the month just ended. Each key names one reminder
    for one month, so a caller can send each only once.
    """
    from datetime import timedelta
    r = RULES
    keys, lines = [], []
    first_next = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    days_left = (first_next - today).days
    if p.get("ssi") and days_left <= 5:
        limit = r["ssi_resource_limit_couple"] if p.get("couple") else r["ssi_resource_limit"]
        keys.append(f"{first_next:%Y-%m}-ssi")
        when = "tomorrow" if days_left == 1 else f"in {days_left} days"
        line = (f"SSI reminder. SSI counts what you own on the first of the month, which is {when}. "
                f"The limit is {money(limit)}.")
        if p.get("countable_resources") is not None:
            room = limit - Decimal(p["countable_resources"])
            line += (f" You last entered {money(p['countable_resources'])} in countable money, "
                     + (f"which leaves {money(room)} of room." if room >= 0
                        else f"which is {money(-room)} over the limit. Spending down or an ABLE account "
                             "before the first can protect SSI; a benefits counselor can help.")
                     + " If that has changed, update it in Benefits Settings.")
        else:
            line += " Enter your countable money in Benefits Settings so this reminder can tell you how close you are."
        lines.append(line)
    if p.get("ssdi") and today.day <= 7:
        last = today.replace(day=1) - timedelta(days=1)
        sga = r["sga_blind"] if p.get("blind") else r["sga"]
        keys.append(f"{today:%Y-%m}-ssdi")
        lines.append(
            f"SSDI monthly check for {last:%B}. Did you earn money from work in {last:%B}? If so, report it to "
            "Social Security promptly, at ssa.gov or 1-800-772-1213. "
            f"Earnings above {money(r['trial_work_month'])} in a month use one of your nine trial work months. "
            f"Above {money(sga)} counts as substantial work"
            + (", using the limit for blind people." if p.get("blind") else ".")
            + " Savings do not affect SSDI, and pretend money in this lab is not income. Investment gains are "
              "usually not work earnings, but trading run like a business could be. A Work Incentives "
              "Planning and Assistance counselor can check your situation for free, through choosework.ssa.gov.")
    if not keys:
        return None
    return {"keys": keys, "text": "\n".join(lines)}


def benefits_text(p):
    r = RULES
    lines = [f"Benefits check, using {r['year']} figures from the Social Security Administration. "
             "General information only, not legal advice."]
    if not any(p.get(flag) for flag in ("ssi", "ssdi", "medicaid", "able")):
        lines.append("You have not said that you receive SSI, SSDI, Medicaid or have an ABLE account. "
                     "Set this in Benefits Settings if any apply, and this check will explain what matters.")
    if p.get("ssi"):
        limit = r["ssi_resource_limit_couple"] if p.get("couple") else r["ssi_resource_limit"]
        rate = r["ssi_federal_rate_couple"] if p.get("couple") else r["ssi_federal_rate"]
        lines.append(f"SSI. The resource limit is {money(limit)}. SSI counts most things you own on the first "
                     "day of each month: cash, bank accounts, investments and cryptocurrency. "
                     f"The most federal SSI pays is {money(rate)} a month, plus any state supplement.")
        if p.get("countable_resources") is not None:
            room = limit - Decimal(p["countable_resources"])
            if room >= 0:
                lines.append(f"You entered {money(p['countable_resources'])} in countable money, which leaves "
                             f"{money(room)} of room under the limit."
                             + (" That is close to the limit. Spending down or moving money into an ABLE account "
                                "before the first of the month can protect SSI." if room < 300 else ""))
            else:
                lines.append(f"You entered {money(p['countable_resources'])}, which is {money(-room)} over the "
                             "limit. SSI can be suspended for months you are over on the first day. "
                             "A benefits counselor can help you plan.")
        lines.append("Real-money trading and SSI: money in a trading or crypto account counts toward the limit, "
                     "and so do any gains once they are in your accounts. This is a major reason this lab uses "
                     "pretend money. Pretend money never counts.")
    if p.get("able"):
        lines.append(f"ABLE account. The first {money(r['able_ssi_exclusion'])} does not count toward SSI's limit. "
                     f"Up to {money(r['able_contribution_limit'])} a year can go in from all sources, more for "
                     "some workers. ABLE investments are limited to the plan's own options, so an ABLE account "
                     "cannot hold a trading bot's positions.")
    elif p.get("ssi"):
        lines.append(f"An ABLE account could protect savings above the SSI limit, up to {money(r['able_ssi_exclusion'])}. "
                     f"From {r['year']}, people whose disability began before age {r['able_onset_age']} can open one.")
    if p.get("ssdi"):
        sga = r["sga_blind"] if p.get("blind") else r["sga"]
        lines.append(f"SSDI. Savings do not affect SSDI. Work earnings above {money(sga)} a month count as "
                     f"substantial work{' (the blind limit)' if p.get('blind') else ''}, and months above "
                     f"{money(r['trial_work_month'])} use up trial work months. Investment gains are usually not "
                     "work earnings, but trading as a business could change that.")
        if p.get("monthly_work_earnings") is not None:
            earned = Decimal(p["monthly_work_earnings"])
            lines.append(f"You entered work earnings of {money(earned)} a month, which is "
                         + ("above" if earned > sga else "below") + " the substantial work limit and "
                         + ("above" if earned > r["trial_work_month"] else "below") + " the trial work amount.")
    if p.get("medicaid"):
        lines.append("Medicaid. Rules vary by state. Many states use the same limit as SSI, and some have none "
                     "for certain programs. Check with your state Medicaid office.")
    lines.append("Real trading gains are taxable, including prediction markets and cryptocurrency. "
                 "Free benefits counseling: the Work Incentives Planning and Assistance program, through "
                 "Ticket to Work at choosework.ssa.gov.")
    return "\n".join(lines)
