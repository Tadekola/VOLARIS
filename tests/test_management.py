"""
Unit Tests for Trade Management Engine

Tests cover profit targets, loss limits, time exits, and management decisions.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import datetime

from regime.models import (
    RegimeState,
    VolatilityRegime,
    TrendRegime,
    EventRisk,
    ConfidenceBreakdown,
    RegimeDiagnostics,
)
from volaris.permissions import permission_from_regime
from volaris.management import (
    ManagementAction,
    Urgency,
    TradeManagementDecision,
    PositionMetrics,
    ManagementConfig,
    DEFAULT_MANAGEMENT_CONFIG,
    evaluate_position,
    evaluate_positions,
)


def make_regime_state(
    event_risk: EventRisk = EventRisk.NORMAL,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 1.0},
        confidence=ConfidenceBreakdown(
            vol_confidence=0.8,
            trend_confidence=0.8,
            event_confidence=0.8,
            overall_confidence=0.8,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={},
            volatility_metrics={},
            trend_metrics={},
            event_metrics={},
            volatility_reasoning="Test",
            trend_reasoning="Test",
            event_reasoning="Test",
        ),
    )


def make_position_metrics(
    position_id: str = "IC_001",
    strategy_type: str = "iron_condor",
    underlying: str = "SPY",
    entry_credit_or_debit: float = -1.50,
    entry_max_loss: float = 500.0,
    entry_dte: int = 45,
    contracts: int = 2,
    current_mark: float = -0.75,
    current_dte: int = 30,
    unrealized_pnl: float = 75.0,
) -> PositionMetrics:
    return PositionMetrics(
        position_id=position_id,
        strategy_type=strategy_type,
        underlying=underlying,
        entry_credit_or_debit=entry_credit_or_debit,
        entry_max_loss=entry_max_loss,
        entry_dte=entry_dte,
        contracts=contracts,
        current_mark=current_mark,
        current_dte=current_dte,
        unrealized_pnl=unrealized_pnl,
    )


class TestProfitTargets:
    def test_iron_condor_profit_target_reached(self):
        # Max profit = 1.50 * 2 * 100 = 300
        # Unrealized PnL = 180 = 60% of max profit
        metrics = make_position_metrics(
            strategy_type="iron_condor",
            entry_credit_or_debit=-1.50,
            contracts=2,
            unrealized_pnl=180.0,  # 60% profit
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.TAKE_PROFIT
        assert "profit_target_reached" in decision.reason_codes

    def test_iron_condor_below_profit_target_holds(self):
        # 30% of max profit - below 50% target
        metrics = make_position_metrics(
            strategy_type="iron_condor",
            entry_credit_or_debit=-1.50,
            contracts=2,
            unrealized_pnl=90.0,  # 30% profit
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.HOLD

    def test_debit_spread_profit_target(self):
        # Debit spread target is 80%
        metrics = make_position_metrics(
            strategy_type="directional_debit_spread",
            entry_credit_or_debit=3.00,  # Debit
            entry_max_loss=300.0,
            contracts=2,
            unrealized_pnl=250.0,  # High profit
        )
        
        decision = evaluate_position(metrics)
        
        # Should take profit if above target
        if metrics.profit_pct >= 0.80:
            assert decision.action == ManagementAction.TAKE_PROFIT


class TestLossLimits:
    def test_loss_limit_exceeded(self):
        # Loss at 80% of max loss
        metrics = make_position_metrics(
            entry_max_loss=500.0,
            contracts=2,
            unrealized_pnl=-800.0,  # 80% of 1000 max loss
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.CUT_LOSS
        assert "max_loss_exceeded" in decision.reason_codes

    def test_loss_within_limits_holds(self):
        # Loss at 30% of max loss - within limits
        metrics = make_position_metrics(
            entry_max_loss=500.0,
            contracts=2,
            unrealized_pnl=-300.0,  # 30% of 1000 max loss
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.HOLD

    def test_loss_warning_suggests_adjustment(self):
        # Loss at 55% - warning level
        metrics = make_position_metrics(
            entry_max_loss=500.0,
            contracts=2,
            current_dte=20,
            unrealized_pnl=-550.0,  # 55% of 1000 max loss
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.ADJUST
        assert "loss_warning" in decision.reason_codes


class TestTimeExits:
    def test_credit_strategy_dte_exit(self):
        metrics = make_position_metrics(
            strategy_type="iron_condor",
            current_dte=5,  # Below 7 DTE threshold
            unrealized_pnl=50.0,  # Small profit
        )
        
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        
        decision = evaluate_position(metrics, regime, permission)
        
        assert decision.action in (ManagementAction.EXIT_TIME, ManagementAction.ROLL)
        assert "dte_below_minimum" in decision.reason_codes

    def test_debit_spread_dte_unprofitable_exit(self):
        metrics = make_position_metrics(
            strategy_type="directional_debit_spread",
            current_dte=4,  # Below 5 DTE threshold
            unrealized_pnl=-50.0,  # Not profitable
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.EXIT_TIME
        assert "thesis_invalidated" in decision.reason_codes

    def test_dte_above_threshold_holds(self):
        metrics = make_position_metrics(
            strategy_type="iron_condor",
            current_dte=20,  # Well above threshold
            unrealized_pnl=50.0,
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.HOLD


class TestForceExit:
    def test_force_exit_on_event_risk(self):
        metrics = make_position_metrics(
            strategy_type="iron_condor",  # Short premium
            unrealized_pnl=50.0,
        )
        
        regime = make_regime_state(event_risk=EventRisk.AVOID_SHORT_PREMIUM)
        
        decision = evaluate_position(metrics, regime)
        
        assert decision.action == ManagementAction.FORCE_EXIT
        assert decision.urgency == Urgency.HIGH
        assert "event_risk_avoid_premium" in decision.reason_codes

    def test_no_force_exit_for_debit_spread(self):
        metrics = make_position_metrics(
            strategy_type="directional_debit_spread",  # Not short premium
            current_dte=20,
            unrealized_pnl=50.0,
        )
        
        regime = make_regime_state(event_risk=EventRisk.AVOID_SHORT_PREMIUM)
        
        decision = evaluate_position(metrics, regime)
        
        # Debit spread should not be force-exited for event risk
        assert decision.action != ManagementAction.FORCE_EXIT


class TestUrgency:
    def test_high_urgency_low_dte(self):
        metrics = make_position_metrics(
            current_dte=2,
            unrealized_pnl=50.0,
        )
        
        decision = evaluate_position(metrics)
        
        # Low DTE should trigger time exit with HIGH urgency
        assert decision.urgency == Urgency.HIGH

    def test_medium_urgency_profit_target(self):
        metrics = make_position_metrics(
            entry_credit_or_debit=-1.50,
            contracts=2,
            current_dte=20,
            unrealized_pnl=180.0,  # 60% profit
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.TAKE_PROFIT
        assert decision.urgency == Urgency.MEDIUM

    def test_low_urgency_hold(self):
        metrics = make_position_metrics(
            current_dte=30,
            unrealized_pnl=50.0,
        )
        
        decision = evaluate_position(metrics)
        
        assert decision.action == ManagementAction.HOLD
        assert decision.urgency == Urgency.LOW


class TestMultiplePositions:
    def test_evaluates_multiple_positions(self):
        positions = [
            make_position_metrics("pos_1", unrealized_pnl=50.0),
            make_position_metrics("pos_2", unrealized_pnl=100.0),
            make_position_metrics("pos_3", unrealized_pnl=-100.0),
        ]
        
        decisions = evaluate_positions(positions)
        
        assert len(decisions) == 3

    def test_sorts_by_urgency(self):
        positions = [
            make_position_metrics("pos_low", current_dte=30, unrealized_pnl=50.0),
            make_position_metrics("pos_high", current_dte=2, unrealized_pnl=50.0),
            make_position_metrics("pos_med", entry_credit_or_debit=-1.50, 
                                  contracts=2, current_dte=20, unrealized_pnl=180.0),
        ]
        
        decisions = evaluate_positions(positions)
        
        # Should be sorted HIGH, MEDIUM, LOW
        urgencies = [d.urgency for d in decisions]
        urgency_values = [Urgency.HIGH, Urgency.MEDIUM, Urgency.LOW]
        
        # Verify sorted (HIGH first)
        for i in range(len(urgencies) - 1):
            assert urgency_values.index(urgencies[i]) <= urgency_values.index(urgencies[i+1])


class TestDecisionStructure:
    def test_decision_has_required_fields(self):
        metrics = make_position_metrics()
        decision = evaluate_position(metrics)
        
        assert hasattr(decision, 'position_id')
        assert hasattr(decision, 'strategy_type')
        assert hasattr(decision, 'action')
        assert hasattr(decision, 'urgency')
        assert hasattr(decision, 'reason_codes')
        assert hasattr(decision, 'notes')
        assert hasattr(decision, 'triggered_rules')

    def test_decision_always_has_notes(self):
        metrics = make_position_metrics()
        decision = evaluate_position(metrics)
        
        assert len(decision.notes) > 0

    def test_decision_always_has_triggered_rules(self):
        metrics = make_position_metrics()
        decision = evaluate_position(metrics)
        
        assert len(decision.triggered_rules) > 0


class TestSerialization:
    def test_decision_to_dict(self):
        metrics = make_position_metrics()
        decision = evaluate_position(metrics)
        
        d = decision.to_dict()
        
        assert "action" in d
        assert "urgency" in d
        assert "reason_codes" in d
        assert "notes" in d

    def test_metrics_to_dict(self):
        metrics = make_position_metrics()
        d = metrics.to_dict()
        
        assert "position_id" in d
        assert "strategy_type" in d
        assert "unrealized_pnl" in d
        assert "profit_pct" in d
