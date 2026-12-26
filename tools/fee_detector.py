
import csv, re, statistics
from collections import defaultdict
from datetime import date
from decimal import Decimal

FEE_PATTERNS = {
    "Overdraft / NSF": r"overdraft|\bod fee\b|\bnsf\b|insufficient|returned item|non-?sufficient|sustained od",
    "Monthly maintenance": r"maintenance|monthly (service|fee)|service charge|acct fee|account fee|min(imum)? bal",
    "ATM": r"\batm\b.*(fee|surcharge|charge)|non-?network|out.of.network",
    "Foreign transaction": r"foreign (trans|exch|tx)|intl (svc|serv)|international (trans|svc)|fx fee",
    "Wire / transfer": r"wire (fee|transfer fee)|incoming wire|outgoing wire|transfer fee",
    "Paper / misc": r"paper statement|stop payment|check image|card replacement|research fee|inactiv|dormant",
    "Interest / late": r"interest charge|finance charge|late (fee|charge)|penalty",
}
GENERIC = re.compile(r"\b(fee|fees|chg|charge|surcharge|penalty|adjustment)\b", re.I)
PURCHASE_HINT = re.compile(r"\b(pos|purchase|debit card|checkcard|visa|mc)\b", re.I)

def parse(path):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({"date": date.fromisoformat(r["date"]),
                         "desc": " ".join(r["description"].split()),
                         "amount": Decimal(r["amount"])})
    return rows

def classify(desc):
    d = desc.lower()
    for name, pat in FEE_PATTERNS.items():
        if re.search(pat, d):
            return name, "high"
    if GENERIC.search(d) and not PURCHASE_HINT.search(d):
        return "Unlabeled fee-like", "low"
    return None, None

def find_fees(rows):
    out = [dict(r, kind=k, confidence=c) for r in rows if r["amount"] < 0
           for k, c in [classify(r["desc"])] if k]
    # amount-signature check: a bank-looking debit of $5-$40 on the same day as another debit,
    # with a description sharing no merchant words and a round-ish amount, is flagged low-confidence.
    by_day = defaultdict(list)
    for r in rows:
        by_day[r["date"]].append(r)
    flagged = {(x["date"], x["desc"], x["amount"]) for x in out}
    for day, items in by_day.items():
        if len(items) < 2:
            continue
        for r in items:
            key = (r["date"], r["desc"], r["amount"])
            if key in flagged or r["amount"] >= 0:
                continue
            if Decimal("5") <= -r["amount"] <= Decimal("40") and (-r["amount"]) % Decimal("0.5") == 0 \
               and re.search(r"\b(bank|acct|account|svc|serv)\b", r["desc"], re.I):
                out.append(dict(r, kind="Possible fee (amount pattern)", confidence="low"))
    return out

def recurring_flat_fees(rows, min_months=3):
    groups = defaultdict(list)
    for r in rows:
        if r["amount"] < 0:
            groups[(re.sub(r"[\d#*]+", "", r["desc"].lower()).strip(), r["amount"])].append(r["date"])
    hits = []
    for (name, amt), days in groups.items():
        months = {(d.year, d.month) for d in days}
        if len(months) >= min_months and len(days) <= len(months) + 1 and -amt <= Decimal("40"):
            hits.append({"description": name, "amount": amt, "months": len(months)})
    return hits

def report(rows):
    fees = find_fees(rows)
    total = sum((-f["amount"] for f in fees), Decimal(0))
    lines = [f"{len(fees)} possible fees, ${total:.2f} in total."]
    for f in sorted(fees, key=lambda f: f["date"]):
        lines.append(f"{f['date']} ${-f['amount']:.2f} {f['kind']} ({f['confidence']}): {f['desc']}")
    return "\n".join(lines)

