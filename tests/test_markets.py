"""Market adapters: offline tests with recorded response shapes. No network access."""
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

from finance_lab import markets
from finance_lab.engine import Lab, validate

NOW = datetime(2026, 12, 10, 6, 39, 34, tzinfo=timezone.utc)
BOOK = {"bids": [["48607.72", "0.00041221", 2]], "asks": [["48607.73", "0.68306176", 11]],
        "sequence": 1, "time": "2026-12-10T06:39:34.042624038Z"}


def market(ticker, bid, ask, closes=NOW + timedelta(hours=2), bid_size="10.00", ask_size="12.00", **extra):
    return {"ticker": ticker, "status": "active", "close_time": closes.isoformat().replace("+00:00", "Z"),
            "title": "Bitcoin price on Dec 10, 2026?", "yes_sub_title": "$48,500 or above",
            "rules_primary": "Resolves Yes if BRTI average is above the strike.",
            "yes_bid_dollars": bid, "yes_ask_dollars": ask,
            "yes_bid_size_fp": bid_size, "yes_ask_size_fp": ask_size, **extra}


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_for(routes, seen=None):
    def opener(request, timeout):
        url = request.full_url
        if seen is not None:
            seen.append(url)
        for prefix, payload in routes.items():
            if url.startswith(prefix):
                if isinstance(payload, Exception):
                    raise payload
                return Response(json.dumps(payload).encode())
        raise AssertionError("unexpected URL " + url)
    return opener


class ParsingTests(unittest.TestCase):
    def test_coinbase_book(self):
        quote = markets.parse_coinbase(BOOK, NOW)
        self.assertEqual((quote["bid"], quote["ask"], quote["ask_size"]), ("48607.72", "48607.73", "0.68306176"))
        for broken in ({}, {"bids": [], "asks": []}, {"bids": [["0", "1"]], "asks": [["1", "1"]]},
                       {"bids": [["2", "1"]], "asks": [["1", "1"]]}):
            with self.subTest(book=broken), self.assertRaises(RuntimeError):
                markets.parse_coinbase(broken, NOW)

    def test_contract_choice_is_soonest_tradeable_nearest_even(self):
        soon = NOW + timedelta(minutes=50)
        chosen = markets.choose_contract([
            market("KXBTCD-A-T1", "0.0000", "0.0100", soon),            # no bid
            market("KXBTCD-A-T2", "0.9000", "0.9200", soon),
            market("KXBTCD-A-T3", "0.4800", "0.5100", soon),            # nearest to even odds
            market("KXBTCD-B-T3", "0.5000", "0.5000", NOW + timedelta(hours=3)),  # later close
            market("KXBTCD-C-T3", "0.5000", "0.5100", NOW + timedelta(minutes=5)),  # too close to close
            market("KXBTCD-A-T4", "0.4900", "0.5000", soon, bid_size="0.00"),     # one-sided depth
            {"ticker": "junk"},
        ], NOW)
        self.assertEqual(chosen["symbol"], "KXBTCD-A-T3")
        self.assertEqual((chosen["bid"], chosen["ask"]), ("0.48", "0.51"))
        self.assertIsNone(markets.choose_contract([market("X", "0.0000", "0.0100")], NOW))


class LiveFrameTests(unittest.TestCase):
    def routes(self, **overrides):
        routes = {markets.COINBASE_BOOK: BOOK,
                  markets.KALSHI_MARKETS + "?": {"markets": [market("KXBTCD-26DEC1017-T48499.99", "0.5200", "0.5500")],
                                                 "cursor": ""}}
        routes.update(overrides)
        return routes

    def test_requires_permission_for_both_feeds(self):
        seen = []
        for flags in ((False, False), (True, False), (False, True)):
            with self.assertRaises(ValueError):
                markets.live_frame(*flags, opener=opener_for(self.routes(), seen))
        self.assertEqual(seen, [])  # no network contact without permission

    def test_builds_a_valid_frame(self):
        frame = markets.live_frame(True, True, opener=opener_for(self.routes()), clock=lambda: NOW)
        validate(frame)
        self.assertEqual(frame["source"], "live")
        self.assertEqual(frame["prediction"]["symbol"], "KXBTCD-26DEC1017-T48499.99")
        self.assertNotIn("settlements", frame)

    def test_reads_settlement_only_for_finalized_held_contracts(self):
        held = "KXBTCD-26DEC1001-T48299.99"
        pending = "KXBTCD-26DEC1001-T48399.99"
        routes = self.routes(**{
            markets.KALSHI_MARKETS + "/" + held: {"market": {"ticker": held, "status": "finalized", "result": "yes",
                                                             "settlement_ts": "2026-12-10T06:01:51Z"}},
            markets.KALSHI_MARKETS + "/" + pending: {"market": {"ticker": pending, "status": "closed", "result": ""}},
        })
        seen = []
        frame = markets.live_frame(True, True, settle=[held, pending, "NOT-KALSHI"],
                                   opener=opener_for(routes, seen), clock=lambda: NOW)
        validate(frame)
        self.assertEqual([(s["symbol"], s["result"]) for s in frame["settlements"]], [(held, "yes")])
        self.assertFalse(any("NOT-KALSHI" in url for url in seen))

    def test_network_failures_record_nothing(self):
        failures = (urllib.error.URLError("offline"),
                    urllib.error.HTTPError(markets.COINBASE_BOOK, 503, "down", {}, None))
        for failure in failures:
            with self.subTest(failure=failure), self.assertRaises(RuntimeError):
                markets.live_frame(True, True, opener=opener_for(self.routes(**{markets.COINBASE_BOOK: failure})))
        empty = self.routes(**{markets.KALSHI_MARKETS + "?": {"markets": [], "cursor": ""}})
        with self.assertRaises(RuntimeError):
            markets.live_frame(True, True, opener=opener_for(empty), clock=lambda: NOW)
        with self.assertRaises(RuntimeError):
            markets.live_frame(True, True, opener=opener_for(self.routes(**{markets.KALSHI_MARKETS + "?": ["x"]})))

    def test_only_https_is_allowed(self):
        with self.assertRaises(RuntimeError):
            markets._get_json("http://example.invalid/")


class ReplayTests(unittest.TestCase):
    def live_frames(self):
        frames = []
        for frame in list(markets.fixture_frames())[:6]:
            frame = json.loads(json.dumps(frame))
            frame["source"] = "live"
            frames.append(frame)
        return frames

    def write(self, folder, frames, extra=()):
        path = Path(folder) / "frames.jsonl"
        path.write_text("".join(json.dumps(f) + "\n" for f in list(frames) + list(extra)))
        return path

    def test_sorts_dedupes_and_skips_synthetic_frames(self):
        live = self.live_frames()
        with tempfile.TemporaryDirectory() as folder:
            path = self.write(folder, reversed(live), extra=[live[0], next(markets.fixture_frames())])
            frames = markets.replay_frames(path)
        self.assertEqual([f["timestamp"] for f in frames], [f["timestamp"] for f in live])
        self.assertTrue(all(f["source"] == "replay" for f in frames))
        lab = Lab(":memory:")
        lab.create_comparison("25", source="replay")
        for frame in frames:
            lab.step(frame)
        self.assertTrue(all(a["frames"] == 6 for a in lab.agents()))
        lab.close()

    def test_conflicts_and_bad_lines_stop_the_replay(self):
        live = self.live_frames()
        conflict = json.loads(json.dumps(live[0]))
        conflict["spot"]["bid"] = "1"
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                markets.replay_frames(self.write(folder, live, extra=[conflict]))
            bad = Path(folder) / "bad.jsonl"
            bad.write_text("{not json\n")
            with self.assertRaises(ValueError):
                markets.replay_frames(bad)


if __name__ == "__main__":
    unittest.main()
