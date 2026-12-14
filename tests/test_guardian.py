"""Unit tests for MistakeLearner, IncomeRiskGuard, and real-money readiness."""

from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from finance_lab.guardian import (
    IncomeProfile,
    MistakeLearner,
    check_trade,
    real_money_readiness,
)


class GuardianTests(unittest.TestCase):
    def test_protects_essentials_and_enforces_conservative_limits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            learner = MistakeLearner(Path(tmp) / "lessons.sqlite3")
            tight = IncomeProfile(
                monthly_income=Decimal("1400"),
                essential_expenses=Decimal("1350"),
                emergency_cushion=Decimal("1000"),
                current_cash=Decimal("1000"),
                risk_tolerance="conservative",
            )
            ok, msg = check_trade(tight, learner, strategy="fairvalue", market="prediction", stake_usd="5", expected_edge="0.05")
            self.assertFalse(ok)
            self.assertIn("protected essentials", msg)

            safe = IncomeProfile(
                monthly_income=Decimal("2000"),
                essential_expenses=Decimal("1400"),
                emergency_cushion=Decimal("1000"),
                current_cash=Decimal("1600"),
                risk_tolerance="conservative",
            )
            ok2, msg2 = check_trade(safe, learner, strategy="fairvalue", market="prediction", stake_usd="5.00", expected_edge="0.04")
            self.assertTrue(ok2, msg2)

    def test_learns_from_consecutive_losses_and_fee_drag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            learner = MistakeLearner(Path(tmp) / "lessons.sqlite3")
            profile = IncomeProfile(
                monthly_income=Decimal("2200"),
                essential_expenses=Decimal("1500"),
                emergency_cushion=Decimal("1000"),
                current_cash=Decimal("1800"),
                risk_tolerance="conservative",
            )
            learner.record_outcome(strategy="fairvalue", market="prediction", expected_edge="0.03", fee_paid="0.50", pnl="-0.60")
            learner.record_outcome(strategy="fairvalue", market="prediction", expected_edge="0.03", fee_paid="0.50", pnl="-0.60")
            boost = learner.adaptive_edge_boost("fairvalue", "prediction")
            self.assertGreaterEqual(boost, Decimal("0.02"))

            ok, msg = check_trade(profile, learner, strategy="fairvalue", market="prediction", stake_usd="5.00", expected_edge="0.035")
            self.assertFalse(ok)
            self.assertIn("adapted safety threshold", msg)

    def test_real_money_readiness_requires_positive_paper_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            learner = MistakeLearner(Path(tmp) / "lessons.sqlite3")
            profile = IncomeProfile(
                monthly_income=Decimal("2200"),
                essential_expenses=Decimal("1500"),
                emergency_cushion=Decimal("1000"),
                current_cash=Decimal("1800"),
            )
            ready, msg = real_money_readiness(profile, learner, min_paper_trades=5)
            self.assertFalse(ready)
            self.assertIn("0/5", msg)
            for _ in range(5):
                learner.record_outcome(strategy="fairvalue", market="prediction", expected_edge="0.05", fee_paid="0.05", pnl="1.25")
            ready2, msg2 = real_money_readiness(profile, learner, min_paper_trades=5)
            self.assertTrue(ready2, msg2)


if __name__ == "__main__":
    unittest.main()
