"""
Unit Tests for Scoring & Selection Engine

Tests cover scoring components, selection logic, and ranking.
"""

import sys
import os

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
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
)
from volaris.sizing.models import PortfolioSnapshot, StrategyBucketRisk
from volaris.selection import (
    ScoreBreakdown,
    TradeRecommendation,
    TopNRecommendations,
    SelectionConfig,
    DEFAULT_SELECTION_CONFIG,
    select_top_trades,
)
from volaris.selection.scorer import (
    score_regime_alignment,
    score_return_on_risk,
    score_diversification,
    calculate_event_risk_penalty,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.HIGH_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.80,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 1.0},
        confidence=ConfidenceBreakdown(
            vol_confidence=overall_confidence,
            trend_confidence=overall_confidence,
            event_confidence=overall_confidence,
            overall_confidence=overall_confidence,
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
) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        account_equity=equity,
        current_open_risk=current_risk,
        strategy_buckets={},
    )


class TestRegimeAlignmentScoring:
    def test_iron_condor_high_iv_range_bound(self):
        candidate = make_mock_candidate(strategy_type="iron_condor")
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        
        score, reason = score_regime_alignment(candidate, regime)
        
        assert score == 100.0
        assert "ideal" in reason.lower()

    def test_iron_condor_low_iv_poor(self):
        candidate = make_mock_candidate(strategy_type="iron_condor")
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        
        score, reason = score_regime_alignment(candidate, regime)
        
        assert score < 50.0
        assert "poor" in reason.lower()

    def test_calendar_low_iv_excellent(self):
        candidate = make_mock_candidate(strategy_type="calendar_diagonal")
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        
        score, reason = score_regime_alignment(candidate, regime)
        
        assert score >= 90.0

    def test_directional_trending_excellent(self):
        candidate = make_mock_candidate(strategy_type="directional_debit_spread")
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.TRENDING_UP,
        )
        
        score, reason = score_regime_alignment(candidate, regime)
        
        assert score >= 90.0


class TestReturnOnRiskScoring:
    def test_excellent_ror(self):
        candidate = make_mock_candidate(max_profit=10.0, max_loss=5.0)  # 2.0x
        
        score, reason = score_return_on_risk(candidate)
        
        assert score == 100.0
        assert "excellent" in reason.lower()

    def test_good_ror(self):
        candidate = make_mock_candidate(max_profit=3.0, max_loss=5.0)  # 0.6x
        
        score, reason = score_return_on_risk(candidate)
        
        assert 70.0 <= score < 100.0
        assert "good" in reason.lower()

    def test_poor_ror(self):
        candidate = make_mock_candidate(max_profit=0.5, max_loss=5.0)  # 0.1x
        
        score, reason = score_return_on_risk(candidate)
        
        assert score < 30.0


class TestEventRiskPenalty:
    def test_normal_no_penalty(self):
        regime = make_regime_state(event_risk=EventRisk.NORMAL)
        
        penalty, reason = calculate_event_risk_penalty(regime)
        
        assert penalty == 0.0

    def test_elevated_penalty(self):
        regime = make_regime_state(event_risk=EventRisk.ELEVATED)
        
        penalty, reason = calculate_event_risk_penalty(regime)
        
        assert penalty < 0
        assert "elevated" in reason.lower()

    def test_avoid_premium_penalty(self):
        regime = make_regime_state(event_risk=EventRisk.AVOID_SHORT_PREMIUM)
        
        penalty, reason = calculate_event_risk_penalty(regime)
        
        assert penalty < -10.0  # Larger penalty


class TestTopNSelection:
    def test_selects_top_n(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [
                make_mock_candidate("iron_condor", max_loss=3.0, max_profit=1.5),
                make_mock_candidate("iron_condor", max_loss=4.0, max_profit=2.0),
                make_mock_candidate("iron_condor", max_loss=5.0, max_profit=2.5),
            ],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        assert isinstance(result, TopNRecommendations)
        assert len(result.recommendations) <= 3

    def test_ranks_by_score(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [
                make_mock_candidate("iron_condor", max_loss=5.0, max_profit=1.0),  # Low RoR
                make_mock_candidate("iron_condor", max_loss=5.0, max_profit=5.0),  # High RoR
            ],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        if len(result.recommendations) >= 2:
            # Higher RoR should rank higher
            assert result.recommendations[0].total_score >= result.recommendations[1].total_score

    def test_rejects_not_allowed_strategies(self):
        # LOW_IV blocks iron condors
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [
                make_mock_candidate("iron_condor"),
            ],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        assert "strategy_not_allowed" in result.rejected_summary

    def test_handles_empty_candidates(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        result = select_top_trades({}, regime, permission, portfolio)
        
        assert result.total_candidates_evaluated == 0
        assert len(result.recommendations) == 0


class TestRecommendationStructure:
    def test_recommendation_has_required_fields(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        if result.recommendations:
            rec = result.recommendations[0]
            assert hasattr(rec, 'candidate')
            assert hasattr(rec, 'sizing_result')
            assert hasattr(rec, 'total_score')
            assert hasattr(rec, 'score_breakdown')
            assert hasattr(rec, 'reasons')
            assert hasattr(rec, 'warnings')
            assert hasattr(rec, 'rank')

    def test_score_breakdown_complete(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        if result.recommendations:
            breakdown = result.recommendations[0].score_breakdown
            assert hasattr(breakdown, 'regime_alignment')
            assert hasattr(breakdown, 'risk_budget_fit')
            assert hasattr(breakdown, 'return_on_risk')
            assert hasattr(breakdown, 'diversification')
            assert hasattr(breakdown, 'liquidity')


class TestPortfolioImpact:
    def test_tracks_portfolio_risk(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio(current_risk=1000.0)
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        assert result.portfolio_risk_before == 1000.0
        if result.approved_count > 0:
            assert result.portfolio_risk_after > result.portfolio_risk_before

    def test_calculates_remaining_capacity(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio(equity=100000.0, current_risk=0.0)
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        max_risk = 100000.0 * 0.07  # 7%
        expected_remaining = max_risk - result.portfolio_risk_after
        assert result.portfolio_capacity_remaining == pytest.approx(expected_remaining, abs=1.0)


class TestSerialization:
    def test_recommendation_to_dict(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        
        if result.recommendations:
            d = result.recommendations[0].to_dict()
            assert "rank" in d
            assert "total_score" in d
            assert "score_breakdown" in d

    def test_top_n_to_dict(self):
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        portfolio = make_portfolio()
        
        candidates = {
            "iron_condor": [make_mock_candidate()],
        }
        
        result = select_top_trades(candidates, regime, permission, portfolio)
        d = result.to_dict()
        
        assert "recommendations" in d
        assert "rejected_summary" in d
        assert "total_candidates_evaluated" in d
