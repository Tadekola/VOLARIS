"""
Unit Tests for Strategy Permissioning Engine

Tests cover all regime combinations and permission logic.
"""

import sys
import os

# Ensure project root is in path for imports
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
from volaris.permissions import (
    StrategyType,
    StrategyConstraints,
    PortfolioRiskCaps,
    PermissionState,
    PermissionDiagnostics,
    PermissionConfig,
    ConfidenceGateConfig,
    DEFAULT_CONFIG,
    permission_from_regime,
    is_strategy_allowed,
    get_allowed_strategies,
    build_matrix_key,
    build_display_key,
    lookup_matrix_entry,
)


# ============================================================================
# Test Fixtures
# ============================================================================

def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.NORMAL_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.8,
    symbol: str = "SPY",
) -> RegimeState:
    """Factory function to create RegimeState for testing."""
    return RegimeState(
        symbol=symbol,
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={
            "vol": 1.0,
            "trend": 1.0,
            "event": 1.0,
            "overall": 0.9,
        },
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
            event_metrics={"days_to_event": 10},
            volatility_reasoning="Test regime",
            trend_reasoning="Test regime",
            event_reasoning="Test regime",
        ),
    )


# ============================================================================
# Model Tests
# ============================================================================

class TestStrategyConstraints:
    """Tests for StrategyConstraints model."""
    
    def test_valid_constraints(self):
        """Test creating valid constraints."""
        c = StrategyConstraints(
            max_risk_per_trade_pct=0.015,
            max_concurrent_trades=3,
            max_alloc_pct=0.20,
            notes=("Test note",),
        )
        assert c.max_risk_per_trade_pct == 0.015
        assert c.max_concurrent_trades == 3
        assert c.max_alloc_pct == 0.20
    
    def test_invalid_risk_pct(self):
        """Test that invalid risk percentage raises error."""
        with pytest.raises(ValueError, match="max_risk_per_trade_pct"):
            StrategyConstraints(
                max_risk_per_trade_pct=1.5,  # Invalid: > 1.0
                max_concurrent_trades=3,
                max_alloc_pct=0.20,
            )
    
    def test_invalid_concurrent_trades(self):
        """Test that negative concurrent trades raises error."""
        with pytest.raises(ValueError, match="max_concurrent_trades"):
            StrategyConstraints(
                max_risk_per_trade_pct=0.015,
                max_concurrent_trades=-1,  # Invalid: < 0
                max_alloc_pct=0.20,
            )
    
    def test_to_dict(self):
        """Test serialization."""
        c = StrategyConstraints(
            max_risk_per_trade_pct=0.015,
            max_concurrent_trades=3,
            max_alloc_pct=0.20,
            notes=("Note 1", "Note 2"),
        )
        d = c.to_dict()
        assert d["max_risk_per_trade_pct"] == 0.015
        assert d["notes"] == ["Note 1", "Note 2"]


class TestPortfolioRiskCaps:
    """Tests for PortfolioRiskCaps model."""
    
    def test_valid_caps(self):
        """Test creating valid caps."""
        caps = PortfolioRiskCaps(
            max_total_risk_pct=0.08,
            max_short_premium_risk_pct=0.05,
            max_long_premium_risk_pct=0.05,
        )
        assert caps.max_total_risk_pct == 0.08
    
    def test_invalid_caps(self):
        """Test that invalid cap raises error."""
        with pytest.raises(ValueError, match="max_total_risk_pct"):
            PortfolioRiskCaps(
                max_total_risk_pct=1.5,  # Invalid
                max_short_premium_risk_pct=0.05,
                max_long_premium_risk_pct=0.05,
            )


class TestPermissionState:
    """Tests for PermissionState model."""
    
    def test_missing_strategy_raises_error(self):
        """Test that missing strategy in allowed dict raises error."""
        with pytest.raises(ValueError, match="Missing allowed entry"):
            PermissionState(
                allowed={StrategyType.IRON_CONDOR: True},  # Missing others
                constraints={
                    StrategyType.IRON_CONDOR: StrategyConstraints(0.01, 1, 0.1),
                    StrategyType.BROKEN_WING_BUTTERFLY: StrategyConstraints(0.01, 1, 0.1),
                    StrategyType.CALENDAR_DIAGONAL: StrategyConstraints(0.01, 1, 0.1),
                    StrategyType.DIRECTIONAL_DEBIT_SPREAD: StrategyConstraints(0.01, 1, 0.1),
                },
                portfolio_risk_caps=PortfolioRiskCaps(0.08, 0.05, 0.05),
                diagnostics=PermissionDiagnostics(
                    matrix_key="TEST",
                    reasons=(),
                    blocked_due_to_event_risk=False,
                    confidence_gate_applied=False,
                ),
            )


# ============================================================================
# Matrix Tests
# ============================================================================

class TestMatrixFunctions:
    """Tests for matrix utility functions."""
    
    def test_build_matrix_key(self):
        """Test building matrix lookup key."""
        key = build_matrix_key(
            VolatilityRegime.HIGH_IV,
            TrendRegime.RANGE_BOUND,
            EventRisk.NORMAL,
        )
        assert key == "HIGH_IV|RANGE_BOUND|NORMAL"
    
    def test_build_display_key(self):
        """Test building human-readable key."""
        key = build_display_key(
            VolatilityRegime.HIGH_IV,
            TrendRegime.RANGE_BOUND,
            EventRisk.NORMAL,
        )
        assert key == "HIGH_IV + RANGE_BOUND + NORMAL"
    
    def test_lookup_existing_entry(self):
        """Test looking up an existing matrix entry."""
        entry = lookup_matrix_entry(
            VolatilityRegime.HIGH_IV,
            TrendRegime.RANGE_BOUND,
            EventRisk.NORMAL,
        )
        # HIGH_IV + RANGE_BOUND + NORMAL should allow IC/BWB
        assert entry.iron_condor == 1.0
        assert entry.broken_wing_butterfly == 1.0


# ============================================================================
# Permission Engine Tests - Core Rules
# ============================================================================

class TestEventRiskBlocking:
    """Tests for Rule 1: AVOID_SHORT_PREMIUM blocks short premium."""
    
    def test_avoid_short_premium_blocks_ic_and_bwb(self):
        """IC and BWB should be blocked when event_risk is AVOID_SHORT_PREMIUM."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,  # Would normally allow
            trend_regime=TrendRegime.RANGE_BOUND,  # Would normally allow
            event_risk=EventRisk.AVOID_SHORT_PREMIUM,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium strategies blocked
        assert not permission.is_allowed(StrategyType.IRON_CONDOR)
        assert not permission.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)
        
        # Long premium strategies still allowed
        assert permission.is_allowed(StrategyType.CALENDAR_DIAGONAL)
        assert permission.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
        
        # Diagnostics should reflect this
        assert permission.diagnostics.blocked_due_to_event_risk
    
    def test_elevated_event_reduces_short_premium(self):
        """Elevated event risk should reduce (not block) short premium caps."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.ELEVATED,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium still allowed but reduced
        assert permission.is_allowed(StrategyType.IRON_CONDOR)
        
        # Check constraints are reduced
        ic_constraints = permission.get_constraints(StrategyType.IRON_CONDOR)
        defaults = DEFAULT_CONFIG.strategy_defaults
        
        # Allocation should be less than default
        assert ic_constraints.max_alloc_pct < defaults.ic_max_alloc


class TestLowIVRules:
    """Tests for Rule 2: LOW_IV blocks short premium, favors long premium."""
    
    def test_low_iv_blocks_short_premium(self):
        """LOW_IV should block IC and BWB regardless of trend."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium blocked
        assert not permission.is_allowed(StrategyType.IRON_CONDOR)
        assert not permission.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)
        
        # Long premium allowed
        assert permission.is_allowed(StrategyType.CALENDAR_DIAGONAL)
        assert permission.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
    
    def test_low_iv_with_trend_favors_debit_spreads(self):
        """LOW_IV + trending should favor directional debit spreads."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.TRENDING_UP,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Debit spread should be fully allowed
        assert permission.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
        
        # Get constraints
        debit_c = permission.get_constraints(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
        cal_c = permission.get_constraints(StrategyType.CALENDAR_DIAGONAL)
        
        # Debit spread should have higher allocation than calendar in trend
        assert debit_c.max_alloc_pct >= cal_c.max_alloc_pct


class TestHighIVRangeboundRules:
    """Tests for Rule 3: HIGH_IV + RANGE_BOUND favors short premium."""
    
    def test_high_iv_rangebound_allows_short_premium(self):
        """HIGH_IV + RANGE_BOUND should allow IC and BWB with full caps."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium fully allowed
        assert permission.is_allowed(StrategyType.IRON_CONDOR)
        assert permission.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)
        
        # Long premium capped (avoid overpaying vega)
        cal_c = permission.get_constraints(StrategyType.CALENDAR_DIAGONAL)
        defaults = DEFAULT_CONFIG.strategy_defaults
        assert cal_c.max_alloc_pct < defaults.cal_max_alloc
    
    def test_high_iv_rangebound_portfolio_caps(self):
        """Portfolio caps should reflect HIGH_IV conditions."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium cap should be available
        assert permission.portfolio_risk_caps.max_short_premium_risk_pct > 0


class TestTrendingRegimeRules:
    """Tests for Rule 4: Trending reduces short premium."""
    
    def test_trending_up_caps_short_premium(self):
        """TRENDING_UP should cap or block short premium."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.TRENDING_UP,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # IC should be capped (may still be allowed but reduced)
        ic_c = permission.get_constraints(StrategyType.IRON_CONDOR)
        defaults = DEFAULT_CONFIG.strategy_defaults
        
        # Max allocation should be significantly reduced
        assert ic_c.max_alloc_pct < defaults.ic_max_alloc * 0.5
    
    def test_trending_down_favors_debit_spreads(self):
        """TRENDING_DOWN should favor directional debit spreads."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.TRENDING_DOWN,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Debit spread should be fully allowed
        assert permission.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
        
        # Get constraints
        debit_c = permission.get_constraints(StrategyType.DIRECTIONAL_DEBIT_SPREAD)
        ic_c = permission.get_constraints(StrategyType.IRON_CONDOR)
        
        # Debit spread should have higher allocation
        assert debit_c.max_alloc_pct > ic_c.max_alloc_pct


class TestConfidenceGate:
    """Tests for Rule 5: Low confidence reduces allocations."""
    
    def test_low_confidence_reduces_allocations(self):
        """Low confidence should reduce all max_alloc_pct values."""
        low_conf_regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
            overall_confidence=0.4,  # Below default 0.6 threshold
        )
        
        high_conf_regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
            overall_confidence=0.9,  # Above threshold
        )
        
        low_perm = permission_from_regime(low_conf_regime)
        high_perm = permission_from_regime(high_conf_regime)
        
        # Low confidence should trigger gate
        assert low_perm.diagnostics.confidence_gate_applied
        assert not high_perm.diagnostics.confidence_gate_applied
        
        # Allocations should be lower with low confidence
        for strategy in StrategyType:
            low_alloc = low_perm.get_constraints(strategy).max_alloc_pct
            high_alloc = high_perm.get_constraints(strategy).max_alloc_pct
            assert low_alloc <= high_alloc
    
    def test_low_confidence_reduces_concurrent_trades(self):
        """Low confidence should reduce max_concurrent_trades."""
        low_conf_regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
            overall_confidence=0.4,
        )
        
        high_conf_regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
            overall_confidence=0.9,
        )
        
        low_perm = permission_from_regime(low_conf_regime)
        high_perm = permission_from_regime(high_conf_regime)
        
        # Check concurrent trades are reduced
        for strategy in StrategyType:
            if high_perm.is_allowed(strategy):
                low_concurrent = low_perm.get_constraints(strategy).max_concurrent_trades
                high_concurrent = high_perm.get_constraints(strategy).max_concurrent_trades
                assert low_concurrent <= high_concurrent


class TestStressedIVRules:
    """Tests for STRESSED_IV regime."""
    
    def test_stressed_iv_blocks_short_premium(self):
        """STRESSED_IV should block all short premium."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.STRESSED_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Short premium blocked
        assert not permission.is_allowed(StrategyType.IRON_CONDOR)
        assert not permission.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)
    
    def test_stressed_iv_minimal_long_premium(self):
        """STRESSED_IV should allow only minimal long premium."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.STRESSED_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        permission = permission_from_regime(regime)
        
        # Long premium should have very reduced caps
        cal_c = permission.get_constraints(StrategyType.CALENDAR_DIAGONAL)
        defaults = DEFAULT_CONFIG.strategy_defaults
        
        # Should be at most 50% of normal
        assert cal_c.max_alloc_pct <= defaults.cal_max_alloc * 0.5


# ============================================================================
# Convenience Function Tests
# ============================================================================

class TestConvenienceFunctions:
    """Tests for convenience functions."""
    
    def test_is_strategy_allowed(self):
        """Test is_strategy_allowed function."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        # IC blocked in LOW_IV
        assert not is_strategy_allowed(regime, StrategyType.IRON_CONDOR)
        
        # Calendar allowed in LOW_IV
        assert is_strategy_allowed(regime, StrategyType.CALENDAR_DIAGONAL)
    
    def test_get_allowed_strategies(self):
        """Test get_allowed_strategies function."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        
        allowed = get_allowed_strategies(regime)
        
        # Should only include long premium
        assert StrategyType.IRON_CONDOR not in allowed
        assert StrategyType.BROKEN_WING_BUTTERFLY not in allowed
        assert StrategyType.CALENDAR_DIAGONAL in allowed
        assert StrategyType.DIRECTIONAL_DEBIT_SPREAD in allowed


# ============================================================================
# Comprehensive Regime Combination Tests
# ============================================================================

class TestAllRegimeCombinations:
    """Test that all regime combinations produce valid outputs."""
    
    @pytest.mark.parametrize("vol_regime", list(VolatilityRegime))
    @pytest.mark.parametrize("trend_regime", list(TrendRegime))
    @pytest.mark.parametrize("event_risk", list(EventRisk))
    def test_all_combinations_produce_valid_permission_state(
        self,
        vol_regime: VolatilityRegime,
        trend_regime: TrendRegime,
        event_risk: EventRisk,
    ):
        """Every regime combination should produce a valid PermissionState."""
        regime = make_regime_state(
            vol_regime=vol_regime,
            trend_regime=trend_regime,
            event_risk=event_risk,
        )
        
        permission = permission_from_regime(regime)
        
        # Verify output structure
        assert isinstance(permission, PermissionState)
        assert len(permission.allowed) == len(StrategyType)
        assert len(permission.constraints) == len(StrategyType)
        
        # Verify constraints are valid
        for strategy in StrategyType:
            c = permission.get_constraints(strategy)
            assert 0.0 <= c.max_risk_per_trade_pct <= 1.0
            assert c.max_concurrent_trades >= 0
            assert 0.0 <= c.max_alloc_pct <= 1.0
        
        # Verify portfolio caps are valid
        caps = permission.portfolio_risk_caps
        assert 0.0 <= caps.max_total_risk_pct <= 1.0
        assert 0.0 <= caps.max_short_premium_risk_pct <= 1.0
        assert 0.0 <= caps.max_long_premium_risk_pct <= 1.0
        
        # Verify diagnostics
        assert permission.diagnostics.matrix_key
        assert isinstance(permission.diagnostics.reasons, tuple)
    
    @pytest.mark.parametrize("vol_regime", list(VolatilityRegime))
    @pytest.mark.parametrize("trend_regime", list(TrendRegime))
    def test_avoid_short_premium_always_blocks_short_strategies(
        self,
        vol_regime: VolatilityRegime,
        trend_regime: TrendRegime,
    ):
        """AVOID_SHORT_PREMIUM should always block IC and BWB."""
        regime = make_regime_state(
            vol_regime=vol_regime,
            trend_regime=trend_regime,
            event_risk=EventRisk.AVOID_SHORT_PREMIUM,
        )
        
        permission = permission_from_regime(regime)
        
        assert not permission.is_allowed(StrategyType.IRON_CONDOR)
        assert not permission.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)


# ============================================================================
# Serialization Tests
# ============================================================================

class TestSerialization:
    """Tests for serialization methods."""
    
    def test_permission_state_to_dict(self):
        """Test PermissionState.to_dict()."""
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        
        d = permission.to_dict()
        
        assert "allowed" in d
        assert "constraints" in d
        assert "portfolio_risk_caps" in d
        assert "diagnostics" in d
        
        # Verify strategy keys are strings (enum values)
        assert "iron_condor" in d["allowed"]
    
    def test_permission_state_summary(self):
        """Test PermissionState.summary() produces readable output."""
        regime = make_regime_state()
        permission = permission_from_regime(regime)
        
        summary = permission.summary()
        
        assert isinstance(summary, str)
        assert "Permission State Summary" in summary
        assert "iron_condor" in summary
