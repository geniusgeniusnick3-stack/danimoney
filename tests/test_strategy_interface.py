"""Tests for strategy_interface.py — the public decision pipeline.

Two things are being pinned down here:

1. Behaviour: every branch of the pipeline (place / hold / veto) and the
   fail-closed guarantees. These are the claims the README makes, so they are
   the things a reader should be able to check mechanically.
2. Boundaries: the module imports nothing outside the standard library and
   contains no network or exchange client. That is what makes the published
   demo safe to run.
"""

from __future__ import annotations

import ast
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from strategy_interface import (
    Decision,
    ExamplePolicy,
    FundingStrategy,
    MarketSnapshot,
    OrderPlan,
    RiskGate,
    replay,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
MODULE_PATH = Path(__file__).resolve().parent.parent / "strategy_interface.py"


def snap(rate=0.045, wallet=1200.0, active=800.0, symbol="USD", frr=0.040):
    # Deliberately untyped parameters: several tests feed strings, None and
    # NaN through this helper to prove the pipeline fails closed on bad input.
    return MarketSnapshot(
        symbol=symbol,
        best_lending_rate=rate,
        frr=frr,
        wallet_balance=wallet,
        active_amount=active,
        captured_at=NOW,
    )


@pytest.fixture()
def policy():
    return ExamplePolicy()


@pytest.fixture()
def strategy(policy):
    return FundingStrategy(policy)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_places_when_market_is_above_floor(strategy, policy):
    d = strategy.decide(snap(rate=0.045, wallet=1200.0, active=800.0))

    assert d.action == "place"
    assert d.plan is not None
    # Sizes to the exposure ceiling, not the whole wallet:
    # total 2000, ceiling 90% -> 1800, minus 800 already active -> 1000.
    assert d.plan.amount == pytest.approx(1000.0)
    assert d.plan.rate == pytest.approx(0.045)
    assert d.plan.duration_days == policy.duration_days
    assert d.reasons, "every decision must record why"


def test_plan_rate_is_never_below_the_floor(strategy):
    # Market above the floor stays as quoted; the floor only ever raises it.
    d = strategy.decide(snap(rate=0.045))
    assert d.plan is not None
    assert d.plan.rate >= strategy.policy.min_rate


def test_numeric_strings_are_coerced_not_rejected(strategy):
    d = strategy.decide(snap(rate="0.045", wallet="1200", active="800"))
    assert d.action == "place"
    assert d.plan is not None


# ---------------------------------------------------------------------------
# Holds: business reasons, not failures
# ---------------------------------------------------------------------------


def test_market_below_floor_holds(strategy):
    d = strategy.decide(snap(rate=0.002))
    assert d.action == "hold"
    assert d.plan is None
    assert any("below the policy floor" in r for r in d.reasons)


def test_no_balance_holds(strategy):
    d = strategy.decide(snap(rate=0.045, wallet=0.0, active=0.0))
    assert d.action == "hold"
    assert any("no lendable balance" in r for r in d.reasons)


def test_zero_rate_holds(strategy):
    d = strategy.decide(snap(rate=0.0))
    assert d.action == "hold"
    assert any("no lendable balance" in r for r in d.reasons)


def test_no_exposure_headroom_holds(strategy):
    # 1995 of 2000 already lent: ceiling 1800 is already breached.
    d = strategy.decide(snap(rate=0.045, wallet=5.0, active=1995.0))
    assert d.action == "hold"
    assert any("no exposure headroom left" in r for r in d.reasons)


def test_cooldown_blocks_a_second_call_in_the_same_cycle(policy):
    s = FundingStrategy(policy)
    first = s.decide(snap(rate=0.045))
    second = s.decide(snap(rate=0.045))

    assert first.action == "place"
    assert second.action == "hold"
    assert second.plan is None
    assert any("cooldown active" in r for r in second.reasons)


# ---------------------------------------------------------------------------
# Fail-closed: bad input must never raise and must never trade
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("rate", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_rate_fails_closed(strategy, rate):
    d = strategy.decide(snap(rate=rate))
    assert d.action == "hold"
    assert d.plan is None
    assert any("non-finite" in r for r in d.reasons)


@pytest.mark.parametrize("field", ["wallet", "active"])
@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_non_finite_balances_fail_closed(strategy, field, value):
    kwargs = {"wallet": 1200.0, "active": 800.0, field: value}
    d = strategy.decide(snap(**kwargs))
    assert d.action == "hold"
    assert d.plan is None
    assert any("non-finite" in r for r in d.reasons)


@pytest.mark.parametrize("bad", [None, "not-a-number", object()])
def test_unreadable_snapshot_fails_closed(strategy, bad):
    d = strategy.decide(snap(rate=bad))
    assert d.action == "hold"
    assert d.plan is None
    assert any("unreadable" in r for r in d.reasons)


def test_entirely_missing_snapshot_fields_fail_closed(strategy):
    d = strategy.decide(snap(rate=None, wallet=None, active=None))
    assert d.action == "hold"
    assert d.plan is None


# ---------------------------------------------------------------------------
# Risk gate
# ---------------------------------------------------------------------------


def test_gate_passes_a_sane_plan(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=100.0, duration_days=30)
    assert gate.evaluate(snap(wallet=1000.0, active=0.0), plan) == []


def test_gate_rejects_exposure_above_ceiling(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=50.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=100.0, active=900.0), plan)
    assert any("above the" in r and "ceiling" in r for r in reasons)


def test_gate_rejects_amount_larger_than_wallet(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=150.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=100.0, active=0.0), plan)
    assert any("exceeds wallet" in r for r in reasons)


def test_gate_rejects_rate_below_floor(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.001, amount=10.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=1000.0, active=0.0), plan)
    assert any("below the policy floor" in r for r in reasons)


def test_gate_rejects_unreadable_input(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=10.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=None), plan)
    assert reasons == ["input unreadable (missing or non-numeric) - fail-closed"]


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_gate_rejects_non_finite_input(policy, bad):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=10.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=bad), plan)
    assert reasons == [
        "input contains non-finite values (NaN/inf) - fail-closed"
    ]


def test_gate_treats_empty_balance_as_unpriceable(policy):
    gate = RiskGate(policy)
    plan = OrderPlan(symbol="USD", rate=0.045, amount=0.0, duration_days=30)
    reasons = gate.evaluate(snap(wallet=0.0, active=0.0), plan)
    assert any("no balance data" in r for r in reasons)


# ---------------------------------------------------------------------------
# Sizing and records
# ---------------------------------------------------------------------------


def test_split_parts_follows_thresholds():
    s = FundingStrategy(ExamplePolicy(split_thresholds=((1000.0, 2), (5000.0, 5))))
    assert s._split_parts(999.0) == 1
    assert s._split_parts(1000.0) == 2
    assert s._split_parts(4999.0) == 2
    assert s._split_parts(5000.0) == 5


def test_part_amount_is_rounded():
    assert OrderPlan("USD", 0.045, 1000.0, 30, parts=5).part_amount == 200.0
    assert OrderPlan("USD", 0.045, 10.0, 30, parts=3).part_amount == 3.33333333


def test_decision_serialises_to_json(strategy):
    d = strategy.decide(snap())
    payload = json.loads(d.to_json())

    assert payload["action"] == "place"
    assert payload["symbol"] == "USD"
    assert payload["decided_at"] == d.decided_at.isoformat()
    assert payload["snapshot"]["captured_at"] == NOW.isoformat()
    assert payload["reasons"] == d.reasons


def test_replay_counts_every_action():
    decisions = [
        Decision(NOW, "USD", "place", None, ["ok"]),
        Decision(NOW, "USD", "hold", None, ["cooldown active (0s < 60s)"]),
        Decision(NOW, "USD", "hold", None, ["cooldown active (0s < 60s)"]),
        Decision(NOW, "USD", "veto", None, ["exposure would reach 95%"]),
    ]
    summary = replay(decisions)

    assert summary["actions"] == {"place": 1, "hold": 2, "veto": 1}
    assert sum(summary["actions"].values()) == len(decisions)
    assert summary["veto_reasons"]["cooldown active"] == 2


def test_replay_of_nothing_is_empty():
    summary = replay([])
    assert summary["actions"] == {"place": 0, "hold": 0, "veto": 0}
    assert summary["veto_reasons"] == {}


# ---------------------------------------------------------------------------
# Boundaries the README claims
# ---------------------------------------------------------------------------


def test_module_uses_only_the_standard_library():
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imported.add(node.module.split(".")[0])

    non_stdlib = {m for m in imported if m not in sys.stdlib_module_names}
    assert non_stdlib == set(), f"non-stdlib imports: {sorted(non_stdlib)}"


def test_module_has_no_network_or_exchange_client():
    tree = ast.parse(MODULE_PATH.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    forbidden = {
        "requests",
        "httpx",
        "aiohttp",
        "urllib.request",
        "http.client",
        "socket",
        "ccxt",
    }
    assert not (imported & forbidden), f"network imports: {sorted(imported & forbidden)}"


def test_demo_entry_point_exists():
    # `python3 strategy_interface.py` is documented in the README, so keep it true.
    assert callable(getattr(sys.modules["strategy_interface"], "_demo", None))


def test_no_production_policy_numbers_are_leaked(policy):
    # Placeholder values only: the real floors/splits live in a private config.
    assert policy.min_rate == 0.01
    assert policy.max_active_ratio == 0.90
    assert policy.split_thresholds == ((1000.0, 1), (5000.0, 5))
    assert not math.isnan(policy.min_rate)
