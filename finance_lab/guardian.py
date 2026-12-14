"""Self-improving mistake learner and limited-income risk guard for Accessible Finances."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import sqlite3
from pathlib import Path

RISK_PROFILES = {
    "conservative": {"max_trade_pct": Decimal("0.01"), "max_daily_loss_pct": Decimal("0.02"), "min_edge_buffer": Decimal("0.03")},
    "cautious": {"max_trade_pct": Decimal("0.015"), "max_daily_loss_pct": Decimal("0.03"), "min_edge_buffer": Decimal("0.025")},
    "balanced": {"max_trade_pct": Decimal("0.02"), "max_daily_loss_pct": Decimal("0.04"), "min_edge_buffer": Decimal("0.02")},
}


@dataclass(frozen=True)
class IncomeProfile:
    """Budget boundaries protecting essential living and disability-related expenses."""

    monthly_income: Decimal
    essential_expenses: Decimal
    emergency_cushion: Decimal
    current_cash: Decimal
    risk_tolerance: str = "conservative"

    @property
    def disposable_risk_capital(self) -> Decimal:
        free_cash = self.current_cash - self.emergency_cushion
        monthly_surplus = self.monthly_income - self.essential_expenses
        usable = min(free_cash, max(Decimal("0"), monthly_surplus))
        return max(Decimal("0.00"), usable.quantize(Decimal("0.01")))


class MistakeLearner:
    """Tracks paper/live trade outcomes in SQLite and adapts edge thresholds after losses."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS trade_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    market TEXT NOT NULL,
                    expected_edge TEXT NOT NULL,
                    fee_paid TEXT NOT NULL,
                    pnl TEXT NOT NULL,
                    mistake_tag TEXT NOT NULL DEFAULT ''
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def record_outcome(
        self,
        *,
        strategy: str,
        market: str,
        expected_edge: Decimal | str,
        fee_paid: Decimal | str,
        pnl: Decimal | str,
        mistake_tag: str = "",
    ) -> None:
        edge_d = Decimal(str(expected_edge))
        fee_d = Decimal(str(fee_paid))
        pnl_d = Decimal(str(pnl))
        tag = mistake_tag.strip()
        if not tag and pnl_d < 0:
            if fee_d > abs(pnl_d) * Decimal("0.5"):
                tag = "fee_drag"
            elif edge_d < Decimal("0.02"):
                tag = "thin_edge"
            else:
                tag = "adverse_move"
        with self._connect() as db:
            db.execute(
                "INSERT INTO trade_lessons(created_at, strategy, market, expected_edge, fee_paid, pnl, mistake_tag) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    strategy,
                    market,
                    str(edge_d),
                    str(fee_d),
                    str(pnl_d),
                    tag,
                ),
            )

    def adaptive_edge_boost(self, strategy: str, market: str) -> Decimal:
        """Increase required edge after consecutive losses or repeated fee-drag mistakes."""
        with self._connect() as db:
            rows = db.execute(
                "SELECT pnl, mistake_tag FROM trade_lessons WHERE strategy = ? AND market = ? ORDER BY id DESC LIMIT 6",
                (strategy, market),
            ).fetchall()
        consecutive_losses = 0
        fee_drags = 0
        for pnl_raw, tag in rows:
            if Decimal(pnl_raw) < 0:
                consecutive_losses += 1
                if tag == "fee_drag":
                    fee_drags += 1
            else:
                break
        boost = Decimal("0.00")
        if consecutive_losses >= 2:
            boost += Decimal("0.01") * Decimal(min(consecutive_losses - 1, 3))
        if fee_drags >= 2:
            boost += Decimal("0.01")
        return boost

    def summary(self) -> dict[str, object]:
        with self._connect() as db:
            rows = db.execute("SELECT pnl, mistake_tag FROM trade_lessons").fetchall()
        total = len(rows)
        wins = sum(1 for p, _ in rows if Decimal(p) > 0)
        net_pnl = sum((Decimal(p) for p, _ in rows), Decimal("0.00"))
        top_mistakes: dict[str, int] = {}
        for _, tag in rows:
            if tag:
                top_mistakes[tag] = top_mistakes.get(tag, 0) + 1
        return {
            "total_trades": total,
            "wins": wins,
            "win_rate": round(wins / total, 4) if total else 0.0,
            "net_pnl": str(net_pnl.quantize(Decimal("0.01"))),
            "mistakes": top_mistakes,
        }


def check_trade(
    profile: IncomeProfile,
    learner: MistakeLearner,
    *,
    strategy: str,
    market: str,
    stake_usd: Decimal | str,
    expected_edge: Decimal | str,
    daily_loss_so_far: Decimal | str = "0",
) -> tuple[bool, str]:
    """Gate a proposed trade against protected essentials, risk tolerance, and learned mistakes."""
    rules = RISK_PROFILES.get(profile.risk_tolerance, RISK_PROFILES["conservative"])
    risk_cap = profile.disposable_risk_capital
    stake = Decimal(str(stake_usd))
    edge = Decimal(str(expected_edge))
    daily_loss = Decimal(str(daily_loss_so_far))

    if risk_cap <= Decimal("0.00"):
        return False, "Blocked: no disposable risk budget above your protected essentials and emergency cushion."

    max_trade = (risk_cap * rules["max_trade_pct"]).quantize(Decimal("0.01"))
    if max_trade < Decimal("1.00"):
        return False, "Blocked: disposable risk budget is too small for a $1.00 minimum trade."
    if stake > max_trade:
        return False, f"Blocked: stake ${stake:.2f} exceeds your {profile.risk_tolerance} ${max_trade:.2f} per-trade limit."

    max_daily = (risk_cap * rules["max_daily_loss_pct"]).quantize(Decimal("0.01"))
    if daily_loss >= max_daily:
        return False, f"Blocked: daily loss ${daily_loss:.2f} reached your ${max_daily:.2f} daily safety limit."

    required_edge = rules["min_edge_buffer"] + learner.adaptive_edge_boost(strategy, market)
    if edge < required_edge:
        return False, f"Blocked: expected edge {edge:.3f} is below adapted safety threshold {required_edge:.3f}."

    return True, f"Approved: stake ${stake:.2f} within ${max_trade:.2f} limit (edge {edge:.3f} >= {required_edge:.3f})."


def real_money_readiness(
    profile: IncomeProfile,
    learner: MistakeLearner,
    *,
    min_paper_trades: int = 30,
) -> tuple[bool, str]:
    """Return plain-language readiness verdict before enabling any real-money account."""
    stats = learner.summary()
    if profile.disposable_risk_capital < Decimal("100.00"):
        return False, "Not ready for real money: build at least $100.00 above essentials and emergency cushion first."
    if stats["total_trades"] < min_paper_trades:
        return False, f"Not ready for real money: {stats['total_trades']}/{min_paper_trades} paper trades completed."
    if Decimal(str(stats["net_pnl"])) <= Decimal("0.00"):
        return False, f"Not ready for real money: paper net P&L is ${stats['net_pnl']} (must be positive)."
    return True, f"Ready for small-stakes review: {stats['total_trades']} paper trades, net P&L ${stats['net_pnl']}."
