"""
Unit Tests for Position Sizing Engine

Tests cover sizing calculations, risk caps, and rejection logic.
"""

import sys
import os
import math

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import date, datetime, timedelta

from regime.models import (
    RegimeState,
    VolatilityRegime,
    TrendRegime,
    EventRisk,
    ConfidenceBreakdown,
    RegimeDiagnostics,
)
from volaris.permissions import permission_from_regime, StrategyType
from volaris.strategies.iron_condor.models import (
    OptionType,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
)
from volaris.sizing import (
    PortfolioSnapshot,
    StrategyBucketRisk,
    SizedTradeIntent,
    SizingRejection,
    RejectionReason,
    SizingConfig,
    DEFAULT_SIZING_CONFIG,
    size_trade,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.NORMAL_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.80,
    risk_multiplier: float = 1.0,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": risk_multiplier},
        confidence=ConfidenceBreakdown(
            vol_confidence=overall_confidence,
            trend_confidence=overall_confidence,
            event_confidence=overall_confidence,
            overall_confidence=overall_confidence,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={"test": True},
            volatility_metrics={"iv_rank": 0.5},
            trend_metrics={"ma_slope": 0.0},
            event_metrics={"days_to_event": 20},
            volatility_reasoning="Test",
            trend_reasoning="Test",
            event_reasoning="Test",
        ),
    )


def make_mock_candidate(
    strategy_type: str = "iron_condor",
    max_loss: float = 5.0,
    max_profit: float = 2.0,
    underlying: str = "SPY",
) -> StrategyCandidate:
    expiration = date.today() + timedelta(days=45)
    
    diagnostics = StrategyDiagnostics(
        construction_method="test",
        short_put_selection="test",
        short_call_selection="test",
        wing_width_rationale="test",
        regime_adjustments=(),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type=strategy_type,
        underlying=underlying,
        expiration=expiration,
        legs=(),
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=440,
        breakeven_high=460,
        probability_of_profit=0.65,
        greeks=GreeksSnapshot(delta=0.0, gamma=0.0, theta=0.05, vega=-0.02),
        diagnostics=diagnostics,
    )


def make_portfolio(
    equity: float = 100000.0,
    current_risk: float = 0.0,
    strategy_buckets: dict = None,
) -> PortfolioSnapshot:
    if strategy_buckets is None:
        strategy_buckets = {}
    
    return PortfolioSnapshot(
        account_equity=equity,
        current_open_risk=current_risk,
        strategy_buckets=strategy_buckets,
    )


class TestBasicSizing:
    def test_sizes_valid_trade(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=5.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        assert result.contracts >= 1

    def test_calculates_correct_contracts(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        # max_loss of 5.0 means $500 per contract
        candidate = make_mock_candidate(max_loss=5.0)
        # 1.5% of $100,000 = $1,500 allowed risk
        # $1,500 / $500 = 3 contracts
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        assert result.contracts == 3
        assert result.per_contract_max_loss == 500.0

    def test_total_max_loss_calculation(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=5.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        assert result.total_max_loss == result.contracts * result.per_contract_max_loss

    def test_percent_of_equity_calculation(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=5.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        expected_pct = result.total_max_loss / 100000.0
        assert result.percent_of_equity == pytest.approx(expected_pct)


class TestConfidenceAdjustments:
    def test_low_confidence_reduces_contracts(self):
        # High confidence
        high_conf_regime = make_regime_state(overall_confidence=0.85)
        # Low confidence
        low_conf_regime = make_regime_state(overall_confidence=0.60)
        
        permission_high = permission_from_regime(high_conf_regime)
        permission_low = permission_from_regime(low_conf_regime)
        
        candidate = make_mock_candidate(max_loss=3.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result_high = size_trade(candidate, permission_high, high_conf_regime, portfolio)
        result_low = size_trade(candidate, permission_low, low_conf_regime, portfolio)
        
        assert isinstance(result_high, SizedTradeIntent)
        assert isinstance(result_low, SizedTradeIntent)
        assert result_low.contracts < result_high.contracts

    def test_very_low_confidence_rejected(self):
        regime = make_regime_state(overall_confidence=0.45)
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.CONFIDENCE_TOO_LOW

    def test_confidence_adjustment_in_diagnostics(self):
        regime = make_regime_state(overall_confidence=0.60)
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=3.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        assert result.diagnostics.confidence_reduction_applied


class TestPortfolioRiskCaps:
    def test_portfolio_at_capacity_rejected(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        # Portfolio already EXCEEDS 7% risk (max)
        portfolio = make_portfolio(equity=100000.0, current_risk=7100.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.PORTFOLIO_RISK_EXCEEDED

    def test_portfolio_cap_limits_sizing(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=5.0)
        # Portfolio at 6% risk, only 1% remaining
        portfolio = make_portfolio(equity=100000.0, current_risk=6000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        # Only $1,000 remaining, $500/contract = 2 contracts max
        assert result.contracts <= 2
        assert result.diagnostics.portfolio_cap_binding


class TestStrategyBucketCaps:
    def test_bucket_at_capacity_rejected(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(strategy_type="iron_condor")
        
        # Iron condor bucket already at max
        bucket = StrategyBucketRisk(
            strategy_type="iron_condor",
            current_risk=3000.0,  # 3% of 100k
            current_risk_pct=0.03,
            open_positions=2,
            max_alloc_pct=0.03,
        )
        portfolio = make_portfolio(
            equity=100000.0,
            current_risk=3000.0,
            strategy_buckets={"iron_condor": bucket},
        )
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.BUCKET_CAPACITY_EXCEEDED

    def test_bucket_cap_limits_sizing(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(strategy_type="iron_condor", max_loss=5.0)
        
        # Bucket has only $500 remaining
        bucket = StrategyBucketRisk(
            strategy_type="iron_condor",
            current_risk=2500.0,
            current_risk_pct=0.025,
            open_positions=1,
            max_alloc_pct=0.03,  # 3% = $3000 max
        )
        portfolio = make_portfolio(
            equity=100000.0,
            current_risk=2500.0,
            strategy_buckets={"iron_condor": bucket},
        )
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        # Only $500 remaining, $500/contract = 1 contract max
        assert result.contracts == 1
        assert result.diagnostics.bucket_cap_binding


class TestRejections:
    def test_strategy_not_allowed_rejected(self):
        # LOW_IV regime blocks iron condors
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(strategy_type="iron_condor")
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.STRATEGY_NOT_ALLOWED

    def test_insufficient_risk_budget_rejected(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        # Very expensive per-contract risk
        candidate = make_mock_candidate(max_loss=50.0)  # $5,000 per contract
        portfolio = make_portfolio(equity=100000.0)
        
        # Only allow very small risk
        from dataclasses import replace
        tight_config = replace(
            DEFAULT_SIZING_CONFIG,
            risk_limits=replace(
                DEFAULT_SIZING_CONFIG.risk_limits,
                base_max_risk_per_trade_pct=0.001,  # 0.1% = $100
            ),
        )
        
        result = size_trade(candidate, permission, regime, portfolio, tight_config)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.INSUFFICIENT_RISK_BUDGET

    def test_invalid_candidate_rejected(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=0)  # Invalid
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        assert result.reason == RejectionReason.INVALID_CANDIDATE


class TestRegimeMultipliers:
    def test_regime_multiplier_applied(self):
        # Normal multiplier
        normal_regime = make_regime_state(risk_multiplier=1.0)
        # Reduced multiplier
        reduced_regime = make_regime_state(risk_multiplier=0.7)
        
        permission_normal = permission_from_regime(normal_regime)
        permission_reduced = permission_from_regime(reduced_regime)
        
        candidate = make_mock_candidate(max_loss=3.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result_normal = size_trade(candidate, permission_normal, normal_regime, portfolio)
        result_reduced = size_trade(candidate, permission_reduced, reduced_regime, portfolio)
        
        assert isinstance(result_normal, SizedTradeIntent)
        assert isinstance(result_reduced, SizedTradeIntent)
        assert result_reduced.contracts < result_normal.contracts

    def test_regime_multiplier_in_diagnostics(self):
        regime = make_regime_state(risk_multiplier=0.8)
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate(max_loss=3.0)
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        assert result.diagnostics.regime_multiplier == 0.8
        assert result.diagnostics.regime_adjustment_applied


class TestDiagnostics:
    def test_diagnostics_complete(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        diag = result.diagnostics
        
        assert diag.base_risk_pct > 0
        assert diag.adjusted_risk_pct > 0
        assert diag.allowed_risk_dollars > 0
        assert diag.per_contract_risk > 0
        assert diag.raw_contracts > 0

    def test_diagnostics_serialization(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        d = result.diagnostics.to_dict()
        
        assert "base_risk_pct" in d
        assert "allowed_risk_dollars" in d


class TestSerialization:
    def test_sized_trade_to_dict(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizedTradeIntent)
        d = result.to_dict()
        
        assert d["strategy_type"] == "iron_condor"
        assert d["contracts"] >= 1
        assert "diagnostics" in d

    def test_rejection_to_dict(self):
        regime = make_regime_state(overall_confidence=0.45)
        permission = permission_from_regime(regime)
        candidate = make_mock_candidate()
        portfolio = make_portfolio(equity=100000.0)
        
        result = size_trade(candidate, permission, regime, portfolio)
        
        assert isinstance(result, SizingRejection)
        d = result.to_dict()
        
        assert d["reason"] == "confidence_too_low"
        assert "reason_details" in d
