"""
Unit tests for planner functions.
"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from finance_lab import household, planner


class PlannerTests(unittest.TestCase):
    """Test cases for planner functions."""

    def test_read_markets(self):
        """Test the read_markets function with various inputs."""
        # Test Bitcoin-only input
        self.assertEqual(planner.read_markets("I want to invest in Bitcoin"), "bitcoin")
        self.assertEqual(planner.read_markets("BTC is my choice"), "bitcoin")
        self.assertEqual(planner.read_markets("crypto currency"), "bitcoin")

        # Test Prediction market input
        self.assertEqual(planner.read_markets("I want to bet on an event"), "prediction")
        self.assertEqual(planner.read_markets("Kalshi prediction market"), "prediction")
        self.assertEqual(planner.read_markets("contract event"), "prediction")

        # Test mixed input
        self.assertEqual(planner.read_markets("I want to invest in both Bitcoin and events"), "both")
        self.assertEqual(planner.read_markets("I want to use both crypto and prediction markets"), "both")

        # Test no match
        self.assertIsNone(planner.read_markets("I want to save money"))

    def test_cli_planner_does_not_create_or_modify_household_db(self):
        lab_py = Path(__file__).resolve().parents[1] / "lab.py"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "experiment.sqlite3"
            hh = root / "household.sqlite3"
            core_state = root / "core"

            def run(*args):
                res = subprocess.run(
                    [sys.executable, "-I", str(lab_py), "--database", str(db), "--household", str(hh),
                     "--core-state", str(core_state), "--json", *args],
                    capture_output=True, text=True, check=True, timeout=30,
                )
                return json.loads(res.stdout)

            # Even without household.sqlite3 existing, planner works and never creates household.sqlite3.
            started = run("planner", "start", "--ai", "off")
            sid = started["id"]
            self.assertFalse(hh.exists())
            self.assertTrue((root / "planner.sqlite3").is_file())
            for msg in ("both", "careful", "25", "yes", "practice", "SSI"):
                reply = run("planner", "say", "--id", str(sid), "--text", msg, "--ai", "off")
            self.assertTrue(reply["ready"])
            self.assertFalse(hh.exists())

            # With an existing household.sqlite3, planner reads benefits read-only and never modifies its bytes.
            home = household.Household(hh)
            home.set_profile(ssdi=True)
            home.close()
            before_hash = hashlib.sha256(hh.read_bytes()).hexdigest()

            started2 = run("planner", "start", "--ai", "off")
            self.assertIn("Household settings", started2["reply"])
            for msg in ("both", "careful", "25", "yes", "practice"):
                reply2 = run("planner", "say", "--id", str(started2["id"]), "--text", msg, "--ai", "off")
            self.assertTrue(reply2["ready"])
            run("planner", "accept", "--id", str(started2["id"]), "--text", "I understand")
            after_hash = hashlib.sha256(hh.read_bytes()).hexdigest()
            self.assertEqual(before_hash, after_hash)
