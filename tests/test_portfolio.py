"""
Unit Tests for Portfolio Risk Aggregation Engine

Tests cover risk aggregation, concentration checks, and Greek aggregation.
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
from volaris.permissions import permission_from_regime
from volaris.strategies.iron_condor.models import GreeksSnapshot
from volaris.sizing.models import PortfolioSnapshot, StrategyBucketRisk
from volaris.portfolio import (
    OpenPosition,
    AggregatedGreeks,
    PortfolioDiagnostics,
    PortfolioConfig,
    DEFAULT_PORTFOLIO_CONFIG,
    aggregate_portfolio,
)
from volaris.portfolio.models import PositionStatus


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.HIGH_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=EventRisk.NORMAL,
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


def make_open_position(
    position_id: str = "pos_1",
    strategy_type: str = "iron_condor",
    underlying: str = "SPY",
    contracts: int = 2,
    per_contract_max_loss: float = 500.0,
    expiration_days: int = 30,
    greeks: GreeksSnapshot = None,
) -> OpenPosition:
    return OpenPosition(
        position_id=position_id,
        strategy_type=strategy_type,
        underlying=underlying,
        contracts=contracts,
        entry_price=-1.50,
        per_contract_max_loss=per_contract_max_loss,
        expiration=date.today() + timedelta(days=expiration_days),
        greeks=greeks,
    )


class TestBasicAggregation:
    def test_empty_portfolio(self):
        result = aggregate_portfolio(100000.0, [])
        
        assert isinstance(result, PortfolioSnapshot)
        assert result.account_equity == 100000.0
        assert result.current_open_risk == 0.0
        assert len(result.strategy_buckets) == 0

    def test_single_position(self):
        positions = [make_open_position(contracts=2, per_contract_max_loss=500.0)]
        result = aggregate_portfolio(100000.0, positions)
        
        assert result.current_open_risk == 1000.0  # 2 * 500
        assert result.current_open_risk_pct == pytest.approx(0.01)

    def test_multiple_positions_same_strategy(self):
        positions = [
            make_open_position("pos_1", contracts=2, per_contract_max_loss=500.0),
            make_open_position("pos_2", contracts=3, per_contract_max_loss=400.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # 2*500 + 3*400 = 1000 + 1200 = 2200
        assert result.current_open_risk == 2200.0
        assert "iron_condor" in result.strategy_buckets
        assert result.strategy_buckets["iron_condor"].current_risk == 2200.0

    def test_multiple_strategies(self):
        positions = [
            make_open_position("pos_1", strategy_type="iron_condor", contracts=2, per_contract_max_loss=500.0),
            make_open_position("pos_2", strategy_type="broken_wing_butterfly", contracts=1, per_contract_max_loss=300.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        assert result.current_open_risk == 1300.0  # 1000 + 300
        assert len(result.strategy_buckets) == 2
        assert result.strategy_buckets["iron_condor"].current_risk == 1000.0
        assert result.strategy_buckets["broken_wing_butterfly"].current_risk == 300.0


class TestRiskByUnderlying:
    def test_single_underlying(self):
        positions = [
            make_open_position("pos_1", underlying="SPY", contracts=2, per_contract_max_loss=500.0),
            make_open_position("pos_2", underlying="SPY", contracts=1, per_contract_max_loss=300.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # All risk is in SPY
        assert result.current_open_risk == 1300.0

    def test_multiple_underlyings(self):
        positions = [
            make_open_position("pos_1", underlying="SPY", contracts=2, per_contract_max_loss=500.0),
            make_open_position("pos_2", underlying="QQQ", contracts=1, per_contract_max_loss=400.0),
            make_open_position("pos_3", underlying="IWM", contracts=1, per_contract_max_loss=300.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        assert result.current_open_risk == 1700.0  # 1000 + 400 + 300


class TestGreeksAggregation:
    def test_aggregates_greeks(self):
        greeks = GreeksSnapshot(delta=0.10, gamma=0.01, theta=-0.05, vega=0.08)
        positions = [
            make_open_position("pos_1", contracts=2, greeks=greeks),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # Access diagnostics through engine
        from volaris.portfolio.engine import _aggregate_greeks
        agg_greeks = _aggregate_greeks(positions, DEFAULT_PORTFOLIO_CONFIG)
        
        assert agg_greeks is not None
        # 2 contracts * 100 multiplier * 0.10 delta = 20
        assert agg_greeks.net_delta == pytest.approx(20.0)
        assert agg_greeks.positions_with_greeks == 1

    def test_missing_greeks_counted(self):
        greeks = GreeksSnapshot(delta=0.10, gamma=0.01, theta=-0.05, vega=0.08)
        positions = [
            make_open_position("pos_1", contracts=2, greeks=greeks),
            make_open_position("pos_2", contracts=1, greeks=None),
        ]
        
        from volaris.portfolio.engine import _aggregate_greeks
        agg_greeks = _aggregate_greeks(positions, DEFAULT_PORTFOLIO_CONFIG)
        
        assert agg_greeks.positions_with_greeks == 1
        assert agg_greeks.positions_missing_greeks == 1


class TestConcentrationChecks:
    def test_underlying_concentration_warning(self):
        # Create position with >2.5% of equity in one underlying
        positions = [
            make_open_position("pos_1", underlying="SPY", contracts=6, per_contract_max_loss=500.0),
        ]
        # 6 * 500 = 3000 = 3% of 100000
        result = aggregate_portfolio(100000.0, positions)
        
        from volaris.portfolio.engine import _check_concentration
        warnings = _check_concentration(
            {"SPY": 3000.0},
            {"iron_condor": 3000.0},
            100000.0,
            None,
            DEFAULT_PORTFOLIO_CONFIG,
        )
        
        # Should have underlying concentration exceeded warning
        underlying_warnings = [w for w in warnings if "underlying" in w.warning_type]
        assert len(underlying_warnings) > 0

    def test_no_warning_under_threshold(self):
        positions = [
            make_open_position("pos_1", underlying="SPY", contracts=1, per_contract_max_loss=500.0),
        ]
        # 500 = 0.5% of 100000 - well under threshold
        
        from volaris.portfolio.engine import _check_concentration
        warnings = _check_concentration(
            {"SPY": 500.0},
            {"iron_condor": 500.0},
            100000.0,
            None,
            DEFAULT_PORTFOLIO_CONFIG,
        )
        
        assert len(warnings) == 0


class TestStrategyBuckets:
    def test_buckets_created(self):
        positions = [
            make_open_position("pos_1", strategy_type="iron_condor", contracts=2),
            make_open_position("pos_2", strategy_type="broken_wing_butterfly", contracts=1, per_contract_max_loss=300.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        assert "iron_condor" in result.strategy_buckets
        assert "broken_wing_butterfly" in result.strategy_buckets

    def test_bucket_position_count(self):
        positions = [
            make_open_position("pos_1", strategy_type="iron_condor", contracts=2),
            make_open_position("pos_2", strategy_type="iron_condor", contracts=3),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        assert result.strategy_buckets["iron_condor"].open_positions == 2

    def test_bucket_risk_percentage(self):
        positions = [
            make_open_position("pos_1", strategy_type="iron_condor", contracts=2, per_contract_max_loss=500.0),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # 1000 / 100000 = 1%
        assert result.strategy_buckets["iron_condor"].current_risk_pct == pytest.approx(0.01)


class TestMissingData:
    def test_missing_max_loss_excluded(self):
        positions = [
            make_open_position("pos_1", contracts=2, per_contract_max_loss=500.0),
            make_open_position("pos_2", contracts=1, per_contract_max_loss=0),  # Missing
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # Only first position counted
        assert result.current_open_risk == 1000.0


class TestNearExpiration:
    def test_near_expiration_flagged(self):
        positions = [
            make_open_position("pos_1", expiration_days=5),  # Near expiration
            make_open_position("pos_2", expiration_days=30),  # Not near
        ]
        
        assert positions[0].is_near_expiration
        assert not positions[1].is_near_expiration


class TestSerialization:
    def test_portfolio_to_dict(self):
        positions = [make_open_position()]
        result = aggregate_portfolio(100000.0, positions)
        
        d = result.to_dict()
        
        assert "account_equity" in d
        assert "current_open_risk" in d
        assert "strategy_buckets" in d

    def test_position_to_dict(self):
        pos = make_open_position()
        d = pos.to_dict()
        
        assert d["position_id"] == "pos_1"
        assert d["strategy_type"] == "iron_condor"
        assert "total_max_loss" in d


class TestPhase4Compatibility:
    def test_compatible_with_sizing(self):
        """Verify output is compatible with Phase 4 size_trade()."""
        positions = [
            make_open_position("pos_1", strategy_type="iron_condor", contracts=2),
        ]
        result = aggregate_portfolio(100000.0, positions)
        
        # Check it has the required attributes for size_trade
        assert hasattr(result, 'account_equity')
        assert hasattr(result, 'current_open_risk')
        assert hasattr(result, 'strategy_buckets')
        assert hasattr(result, 'get_bucket_risk')
        
        # Can get bucket risk
        bucket = result.get_bucket_risk("iron_condor")
        assert bucket is not None
        assert bucket.current_risk == 1000.0
