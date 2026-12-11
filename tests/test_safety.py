"""Guards for the simulation-only rule: no order endpoints, credentials or write requests."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = sorted((ROOT / "finance_lab").glob("*.py")) + [ROOT / "lab.py"] + sorted((ROOT / "mac").glob("*.swift"))
FORBIDDEN = [
    (r"/portfolio/orders|/orders\b|create_order|place_order|cancel_order", "an order endpoint"),
    (r"api[_-]?key|api[_-]?secret|private[_-]?key|KALSHI-ACCESS|CB-ACCESS", "an account credential"),
    (r"[\"']Authorization[\"']\s*[:,]", "an authorization header"),
    (r"method\s*=\s*[\"'](POST|PUT|DELETE|PATCH)", "a write request"),
]


class SimulationOnlyTests(unittest.TestCase):
    def test_no_order_paths_credentials_or_write_requests(self):
        self.assertTrue(CODE)
        for path in CODE:
            text = path.read_text(encoding="utf-8")
            for pattern, meaning in FORBIDDEN:
                self.assertIsNone(re.search(pattern, text, re.IGNORECASE),
                                  f"{path.name} appears to contain {meaning}. This project is simulation only.")

    def test_market_feeds_are_https_get_only(self):
        text = (ROOT / "finance_lab" / "markets.py").read_text(encoding="utf-8")
        urls = re.findall(r"https?://[^\s\"']+", text)
        self.assertTrue(urls)
        self.assertTrue(all(u.startswith("https://api.exchange.coinbase.com/products/")
                            or u.startswith("https://api.elections.kalshi.com/trade-api/v2/markets") for u in urls), urls)


class RecorderStallTests(unittest.TestCase):
    def test_stall_needs_three_intervals_and_ten_minutes(self):
        from datetime import datetime, timezone
        from finance_lab.recorder import _stalled
        now = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
        self.assertFalse(_stalled({"last_attempt": "2026-12-11T07:55:00Z"}, 60, now))
        self.assertTrue(_stalled({"last_attempt": "2026-12-11T07:45:00Z"}, 60, now))
        self.assertFalse(_stalled({}, 60, now))


if __name__ == "__main__":
    unittest.main()
