"""
Funding strategy interface - public demonstration module.

WHAT THIS SHOWS
---------------
  1. The decision pipeline:  market snapshot -> policy -> risk gate -> order plan
  2. How a risk gate vetoes a decision (fail-closed, never fail-open)
  3. How every decision is recorded so a run can be replayed and audited

WHAT THIS DOES NOT SHOW
-----------------------
  Production policy values. Rate floors, split sizes, spread multipliers,
  duration thresholds and DCA limits live in a private config that is NOT
  part of this repository. This module accepts an ``ExamplePolicy`` so the
  architecture stays reviewable without publishing the numbers.

  It also contains no exchange authentication and no order-submission path.
  Read paths only; there is no write path in this file at all.

WHY THE SEPARATION EXISTS
-------------------------
  The same reason a restaurant can show you its kitchen without handing over
  the recipe book. The machinery is honest and inspectable; the seasoning is
  the business.

Run it:
    python strategy_interface.py
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Iterable, Sequence

log = logging.getLogger("funding.strategy")

# --------------------------------------------------------------------------
# Domain objects
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class MarketSnapshot:
    """Point-in-time view of the funding market for one currency.

    Deliberately a frozen value object: a decision must be reproducible from
    the snapshot it was made on. If the snapshot can mutate mid-decision,
    replay stops being meaningful.
    """

    symbol: str
    best_lending_rate: float      # annualised, as the exchange reports it
    frr: float                    # exchange reference rate
    wallet_balance: float         # available in the funding wallet
    active_amount: float          # already lent out
    captured_at: datetime


@dataclass(frozen=True)
class ExamplePolicy:
    """Placeholder policy. Every number here is an obvious example value.

    The production engine builds this object from a private config file. The
    shape is what matters publicly: a policy is data, not code, so a decision
    can be replayed against the exact policy that produced it.
    """

    min_rate: float = 0.01          # 1% - obviously a placeholder
    max_active_ratio: float = 0.90  # never lend 100% of the wallet
    split_thresholds: Sequence[tuple[float, int]] = ((1000.0, 1), (5000.0, 5))
    duration_days: int = 30
    cooldown_seconds: int = 60


@dataclass
class OrderPlan:
    """What the strategy wants to do. Still not an order - a proposal."""

    symbol: str
    rate: float
    amount: float
    duration_days: int
    parts: int = 1

    @property
    def part_amount(self) -> float:
        return round(self.amount / self.parts, 8)


@dataclass
class Decision:
    """Audit record. One of these exists for every cycle, including vetoes.

    Recording vetoes is the whole point: a strategy you cannot audit after a
    bad week is a strategy you cannot improve.
    """

    decided_at: datetime
    symbol: str
    action: str                  # "place" | "hold" | "veto"
    plan: OrderPlan | None
    reasons: list[str] = field(default_factory=list)
    snapshot: MarketSnapshot | None = None

    def to_json(self) -> str:
        d = asdict(self)
        d["decided_at"] = self.decided_at.isoformat()
        if self.snapshot:
            d["snapshot"]["captured_at"] = self.snapshot.captured_at.isoformat()
        return json.dumps(d, ensure_ascii=False)


# --------------------------------------------------------------------------
# Risk gate
# --------------------------------------------------------------------------


class RiskGate:
    """Fail-closed pre-trade checks.

    Design rule: if a check cannot be evaluated, the answer is NO. A gate that
    fails open (allows the trade when data is missing) is worse than no gate,
    because it looks like protection while providing none.
    """

    def __init__(self, policy: ExamplePolicy):
        self.policy = policy

    def evaluate(self, snap: MarketSnapshot, plan: OrderPlan) -> list[str]:
        """Return reasons to reject. Empty list means the plan may proceed."""
        # Coerce first: unreadable input must become a veto, not an exception.
        # An exception is not fail-closed - it is a crash inside a live cycle.
        try:
            wallet = float(snap.wallet_balance)
            active = float(snap.active_amount)
            amount = float(plan.amount)
            rate = float(plan.rate)
        except (TypeError, ValueError):
            return ["input unreadable (missing or non-numeric) - fail-closed"]

        if not all(math.isfinite(v) for v in (wallet, active, amount, rate)):
            return ["input contains non-finite values (NaN/inf) - fail-closed"]

        reasons: list[str] = []

        # 1. Never commit the entire wallet.
        total = wallet + active
        if total <= 0:
            reasons.append("no balance data - cannot evaluate exposure (fail-closed)")
        elif (active + amount) / total > self.policy.max_active_ratio:
            reasons.append(
                f"exposure would reach "
                f"{(active + amount) / total:.0%}, "
                f"above the {self.policy.max_active_ratio:.0%} ceiling"
            )

        # 2. Refuse to quote below the policy floor.
        if rate < self.policy.min_rate:
            reasons.append(
                f"rate {rate:.4%} is below the policy floor "
                f"{self.policy.min_rate:.4%}"
            )

        # 3. Sanity: a plan larger than the wallet is a bug, not an opportunity.
        if amount > wallet:
            reasons.append(
                f"plan amount {amount:.2f} exceeds wallet {wallet:.2f}"
            )

        return reasons


# --------------------------------------------------------------------------
# Strategy
# --------------------------------------------------------------------------


class FundingStrategy:
    """Turns a snapshot into a decision. Pure: no I/O, no exchange calls."""

    def __init__(self, policy: ExamplePolicy, gate: RiskGate | None = None):
        self.policy = policy
        self.gate = gate or RiskGate(policy)
        self._last_decision: datetime | None = None

    def _split_parts(self, amount: float) -> int:
        """Larger size -> more parts. Reduces single-order footprint."""
        parts = 1
        for threshold, n in self.policy.split_thresholds:
            if amount >= threshold:
                parts = n
        return parts

    def decide(self, snap: MarketSnapshot) -> Decision:
        now = datetime.now(timezone.utc)

        # Cooldown: do not churn orders in a tight loop.
        if self._last_decision is not None:
            elapsed = (now - self._last_decision).total_seconds()
            if elapsed < self.policy.cooldown_seconds:
                return Decision(
                    decided_at=now,
                    symbol=snap.symbol,
                    action="hold",
                    plan=None,
                    reasons=[f"cooldown active ({elapsed:.0f}s "
                             f"< {self.policy.cooldown_seconds}s)"],
                    snapshot=snap,
                )

        # Coerce once, up front: malformed market data must never raise inside a
        # live cycle. The whole entry point is fail-closed, not just the gate.
        try:
            rate = float(snap.best_lending_rate)
            wallet = float(snap.wallet_balance)
            active = float(snap.active_amount)
        except (TypeError, ValueError):
            self._last_decision = now
            return Decision(
                decided_at=now, symbol=snap.symbol, action="hold", plan=None,
                reasons=["market snapshot unreadable (missing or non-numeric) "
                         "- fail-closed"],
                snapshot=snap,
            )

        # NaN and infinity parse fine but compare false against every bound, so a
        # broken feed would sail through every check and place an order. Reject
        # them explicitly rather than relying on comparisons.
        if not all(math.isfinite(v) for v in (rate, wallet, active)):
            self._last_decision = now
            return Decision(
                decided_at=now, symbol=snap.symbol, action="hold", plan=None,
                reasons=["market snapshot contains non-finite values (NaN/inf) "
                         "- fail-closed"],
                snapshot=snap,
            )

        if rate <= 0 or wallet <= 0:
            self._last_decision = now
            return Decision(
                decided_at=now, symbol=snap.symbol, action="hold", plan=None,
                reasons=["no lendable balance or no market rate"],
                snapshot=snap,
            )

        # Market below policy floor: sit out rather than quote unreasonably.
        # Quoting above the market does not fill; it only hides the decision.
        if rate < self.policy.min_rate:
            self._last_decision = now
            return Decision(
                decided_at=now, symbol=snap.symbol, action="hold", plan=None,
                reasons=[f"market rate {rate:.4%} is below "
                         f"the policy floor {self.policy.min_rate:.4%}"],
                snapshot=snap,
            )

        # Size the order to the exposure ceiling rather than the whole wallet:
        # never commit 100% of capital to a single venue state.
        total = wallet + active
        headroom = total * self.policy.max_active_ratio - active
        amount = round(min(wallet, max(headroom, 0.0)), 8)

        if amount <= 0:
            self._last_decision = now
            return Decision(
                decided_at=now, symbol=snap.symbol, action="hold", plan=None,
                reasons=[f"no exposure headroom left "
                         f"(active {active:.2f} of {total:.2f} total)"],
                snapshot=snap,
            )

        plan = OrderPlan(
            symbol=snap.symbol,
            rate=max(rate, self.policy.min_rate),
            amount=amount,
            duration_days=self.policy.duration_days,
            parts=self._split_parts(amount),
        )

        reasons = self.gate.evaluate(snap, plan)
        self._last_decision = now

        if reasons:
            log.warning("%s vetoed: %s", snap.symbol, "; ".join(reasons))
            return Decision(
                decided_at=now, symbol=snap.symbol, action="veto",
                plan=plan, reasons=reasons, snapshot=snap,
            )

        exposure_pct = (active + amount) / total if total else 0.0
        return Decision(
            decided_at=now, symbol=snap.symbol, action="place", plan=plan,
            reasons=[
                f"passed gate: exposure {exposure_pct:.0%} within "
                f"{self.policy.max_active_ratio:.0%} ceiling",
                f"rate {plan.rate:.4%} at or above floor "
                f"{self.policy.min_rate:.4%}",
            ],
            snapshot=snap,
        )


# --------------------------------------------------------------------------
# Replay
# --------------------------------------------------------------------------


def replay(decisions: Iterable[Decision]) -> dict:
    """Summarise a recorded run. The only way to answer 'why did it do that?'"""
    counts = {"place": 0, "hold": 0, "veto": 0}
    veto_reasons: dict[str, int] = {}
    for d in decisions:
        counts[d.action] = counts.get(d.action, 0) + 1
        for r in d.reasons:
            key = r.split("(")[0].strip()[:60]
            veto_reasons[key] = veto_reasons.get(key, 0) + 1
    return {"actions": counts, "veto_reasons": veto_reasons}


# --------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------


def _demo() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    policy = ExamplePolicy()
    now = datetime.now(timezone.utc)

    scenarios = [
        ("normal market",        MarketSnapshot("USD", 0.0450, 0.0400, 1200.0, 800.0, now)),
        ("wallet nearly lent",   MarketSnapshot("USD", 0.0450, 0.0400, 5.0, 1995.0, now)),
        ("market below floor",   MarketSnapshot("USD", 0.0020, 0.0015, 500.0, 400.0, now)),
        ("no balance",           MarketSnapshot("USD", 0.0450, 0.0400, 0.0, 0.0, now)),
    ]

    decisions = []
    for label, snap in scenarios:
        # Fresh strategy per scenario so the cooldown does not mask the reason.
        strategy = FundingStrategy(policy)
        d = strategy.decide(snap)
        decisions.append(d)
        print(f"\n[{label}] -> {d.action}")
        if d.plan:
            print(f"    plan: {d.plan.part_amount} x {d.plan.parts} @ "
                  f"{d.plan.rate:.4%} for {d.plan.duration_days}d")
        for r in d.reasons:
            print(f"    ! {r}")

    # Cooldown: the same strategy called twice in quick succession.
    print("\n[cooldown] -> two calls back to back on one strategy")
    strategy = FundingStrategy(policy)
    first = strategy.decide(MarketSnapshot("USD", 0.0450, 0.0400, 1200.0, 800.0, now))
    second = strategy.decide(MarketSnapshot("USD", 0.0450, 0.0400, 1200.0, 800.0, now))
    print(f"    first:  {first.action}   second: {second.action}")
    for r in second.reasons:
        print(f"    ! {r}")

    print("\nreplay summary:", json.dumps(replay(decisions), indent=2))


if __name__ == "__main__":
    _demo()
