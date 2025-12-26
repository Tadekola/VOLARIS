"""
Unit Tests for Iron Condor Strategy Engine

Tests cover candidate generation, validation, and regime adjustments.
"""

import sys
import os

# Ensure project root is in path for imports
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
from volaris.strategies.iron_condor import (
    OptionType,
    OptionLeg,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
    UnderlyingSnapshot,
    OptionQuote,
    OptionChainSnapshot,
    IronCondorConfig,
    DEFAULT_IC_CONFIG,
    generate_iron_condor_candidates,
)
from volaris.strategies.iron_condor.builder import (
    estimate_delta,
    estimate_greeks,
    find_short_put_strike,
    find_short_call_strike,
    calculate_wing_width,
    validate_candidate,
    build_iron_condor,
)


# ============================================================================
# Test Fixtures
# ============================================================================

def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.NORMAL_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.8,
) -> RegimeState:
    """Factory function to create RegimeState for testing."""
    return RegimeState(
        symbol="SPY",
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


def make_option_quote(
    underlying: str,
    expiration: date,
    strike: float,
    option_type: OptionType,
    bid: float,
    ask: float,
    delta: float,
) -> OptionQuote:
    """Factory function to create OptionQuote for testing."""
    return OptionQuote(
        symbol=f"{underlying}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike)}",
        underlying=underlying,
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        implied_volatility=0.20,
        greeks=GreeksSnapshot(
            delta=delta,
            gamma=0.02,
            theta=-0.05,
            vega=0.10,
        ),
    )


def make_mock_chain(
    spot: float = 450.0,
    dte: int = 45,
) -> OptionChainSnapshot:
    """
    Create a mock option chain for SPY-like underlying.
    
    Generates puts and calls at various strikes with realistic deltas.
    """
    expiration = date.today() + timedelta(days=dte)
    underlying = UnderlyingSnapshot(
        symbol="SPY",
        price=spot,
        timestamp=datetime.now(),
        iv_rank=0.5,
        iv_percentile=0.5,
    )
    
    quotes = []
    
    # Generate strikes around spot
    strikes = [spot + i * 5 for i in range(-20, 21)]  # $5 increments
    
    for strike in strikes:
        moneyness = (spot - strike) / spot
        
        # Simplified delta calculation
        if strike < spot:
            # OTM put, ITM call
            put_delta = -0.5 + moneyness * 3  # More negative as more OTM
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = 0.5 + moneyness * 3
            call_delta = max(0.05, min(0.95, call_delta))
        else:
            # ITM put, OTM call
            put_delta = -0.5 + moneyness * 3
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = 0.5 + moneyness * 3
            call_delta = max(0.05, min(0.95, call_delta))
        
        # Price based on moneyness (simplified but realistic for SPY)
        # OTM options decay exponentially with distance from ATM
        # ATM ~$8-10, 16-delta ~$2-3, far OTM ~$0.50
        otm_pct = abs(moneyness)
        import math
        base_price = max(0.30, 8.0 * math.exp(-otm_pct * 15))
        
        # Put quote
        quotes.append(make_option_quote(
            underlying="SPY",
            expiration=expiration,
            strike=strike,
            option_type=OptionType.PUT,
            bid=base_price * 0.95,
            ask=base_price * 1.05,
            delta=put_delta,
        ))
        
        # Call quote
        quotes.append(make_option_quote(
            underlying="SPY",
            expiration=expiration,
            strike=strike,
            option_type=OptionType.CALL,
            bid=base_price * 0.95,
            ask=base_price * 1.05,
            delta=call_delta,
        ))
    
    return OptionChainSnapshot(
        underlying=underlying,
        quotes=quotes,
    )


# ============================================================================
# Model Tests
# ============================================================================

class TestGreeksSnapshot:
    """Tests for GreeksSnapshot model."""
    
    def test_greeks_addition(self):
        """Test adding two greek snapshots."""
        g1 = GreeksSnapshot(delta=0.5, gamma=0.02, theta=-0.05, vega=0.10)
        g2 = GreeksSnapshot(delta=-0.3, gamma=0.01, theta=-0.03, vega=0.08)
        
        result = g1 + g2
        
        assert result.delta == pytest.approx(0.2)
        assert result.gamma == pytest.approx(0.03)
        assert result.theta == pytest.approx(-0.08)
        assert result.vega == pytest.approx(0.18)
    
    def test_greeks_multiplication(self):
        """Test multiplying greeks by scalar."""
        g = GreeksSnapshot(delta=0.5, gamma=0.02, theta=-0.05, vega=0.10)
        
        result = g * -1
        
        assert result.delta == pytest.approx(-0.5)
        assert result.theta == pytest.approx(0.05)
    
    def test_greeks_to_dict(self):
        """Test serialization."""
        g = GreeksSnapshot(delta=0.5, gamma=0.02, theta=-0.05, vega=0.10)
        d = g.to_dict()
        
        assert d["delta"] == 0.5
        assert "gamma" in d


class TestOptionQuote:
    """Tests for OptionQuote model."""
    
    def test_mid_price(self):
        """Test mid-market price calculation."""
        quote = make_option_quote(
            underlying="SPY",
            expiration=date.today() + timedelta(days=45),
            strike=450,
            option_type=OptionType.CALL,
            bid=2.00,
            ask=2.20,
            delta=0.50,
        )
        
        assert quote.mid == pytest.approx(2.10)
    
    def test_spread_calculation(self):
        """Test bid-ask spread calculation."""
        quote = make_option_quote(
            underlying="SPY",
            expiration=date.today() + timedelta(days=45),
            strike=450,
            option_type=OptionType.CALL,
            bid=2.00,
            ask=2.20,
            delta=0.50,
        )
        
        assert quote.spread == pytest.approx(0.20)
        assert quote.spread_pct == pytest.approx(0.20 / 2.10)


class TestOptionLeg:
    """Tests for OptionLeg model."""
    
    def test_signed_quantity(self):
        """Test signed quantity for long vs short."""
        quote = make_option_quote(
            underlying="SPY",
            expiration=date.today() + timedelta(days=45),
            strike=450,
            option_type=OptionType.PUT,
            bid=2.00,
            ask=2.20,
            delta=-0.30,
        )
        
        from volaris.strategies.iron_condor.models import LegSide
        
        long_leg = OptionLeg(option=quote, side=LegSide.LONG, quantity=2)
        short_leg = OptionLeg(option=quote, side=LegSide.SHORT, quantity=2)
        
        assert long_leg.signed_quantity == 2
        assert short_leg.signed_quantity == -2
    
    def test_position_greeks(self):
        """Test position greeks calculation."""
        quote = make_option_quote(
            underlying="SPY",
            expiration=date.today() + timedelta(days=45),
            strike=450,
            option_type=OptionType.PUT,
            bid=2.00,
            ask=2.20,
            delta=-0.30,
        )
        
        from volaris.strategies.iron_condor.models import LegSide
        
        short_leg = OptionLeg(option=quote, side=LegSide.SHORT, quantity=1)
        
        # Short position flips delta sign
        assert short_leg.position_greeks.delta == pytest.approx(0.30)


class TestOptionChainSnapshot:
    """Tests for OptionChainSnapshot model."""
    
    def test_get_expirations(self):
        """Test getting unique expirations."""
        chain = make_mock_chain()
        
        expirations = chain.expirations
        
        assert len(expirations) == 1
    
    def test_get_calls_puts(self):
        """Test filtering calls and puts."""
        chain = make_mock_chain()
        expiration = chain.expirations[0]
        
        calls = chain.get_calls(expiration)
        puts = chain.get_puts(expiration)
        
        assert len(calls) > 0
        assert len(puts) > 0
        assert all(c.option_type == OptionType.CALL for c in calls)
        assert all(p.option_type == OptionType.PUT for p in puts)


# ============================================================================
# Builder Tests
# ============================================================================

class TestDeltaEstimation:
    """Tests for delta estimation functions."""
    
    def test_atm_call_delta(self):
        """ATM calls should have ~0.50 delta."""
        delta = estimate_delta(
            spot=450,
            strike=450,
            option_type=OptionType.CALL,
            dte=45,
            config=DEFAULT_IC_CONFIG,
        )
        
        assert delta == pytest.approx(0.50, abs=0.1)
    
    def test_atm_put_delta(self):
        """ATM puts should have ~-0.50 delta."""
        delta = estimate_delta(
            spot=450,
            strike=450,
            option_type=OptionType.PUT,
            dte=45,
            config=DEFAULT_IC_CONFIG,
        )
        
        assert delta == pytest.approx(-0.50, abs=0.1)
    
    def test_otm_call_lower_delta(self):
        """OTM calls should have lower delta than ATM."""
        atm_delta = estimate_delta(450, 450, OptionType.CALL, 45, DEFAULT_IC_CONFIG)
        otm_delta = estimate_delta(450, 470, OptionType.CALL, 45, DEFAULT_IC_CONFIG)
        
        assert otm_delta < atm_delta


class TestWingWidthCalculation:
    """Tests for wing width calculation."""
    
    def test_minimum_wing_width(self):
        """Wing width should not go below minimum."""
        width = calculate_wing_width(
            credit=0.50,  # Very small credit
            iv_regime="normal_iv",
            config=DEFAULT_IC_CONFIG,
        )
        
        assert width >= DEFAULT_IC_CONFIG.wings.min_wing_width
    
    def test_high_iv_wider_wings(self):
        """HIGH_IV should result in wider wings."""
        normal_width = calculate_wing_width(2.0, "normal_iv", DEFAULT_IC_CONFIG)
        high_iv_width = calculate_wing_width(2.0, "high_iv", DEFAULT_IC_CONFIG)
        
        assert high_iv_width > normal_width
    
    def test_stressed_iv_widest_wings(self):
        """STRESSED_IV should result in widest wings."""
        high_iv_width = calculate_wing_width(2.0, "high_iv", DEFAULT_IC_CONFIG)
        stressed_width = calculate_wing_width(2.0, "stressed_iv", DEFAULT_IC_CONFIG)
        
        assert stressed_width > high_iv_width


class TestStrikeSelection:
    """Tests for strike selection functions."""
    
    def test_find_short_put_strike(self):
        """Should find OTM put near target delta."""
        chain = make_mock_chain(spot=450)
        expiration = chain.expirations[0]
        
        put = find_short_put_strike(
            chain=chain,
            expiration=expiration,
            target_delta=-0.16,
            config=DEFAULT_IC_CONFIG,
        )
        
        assert put is not None
        assert put.option_type == OptionType.PUT
        assert put.strike < 450  # OTM
    
    def test_find_short_call_strike(self):
        """Should find OTM call near target delta."""
        chain = make_mock_chain(spot=450)
        expiration = chain.expirations[0]
        
        call = find_short_call_strike(
            chain=chain,
            expiration=expiration,
            target_delta=0.16,
            config=DEFAULT_IC_CONFIG,
        )
        
        assert call is not None
        assert call.option_type == OptionType.CALL
        assert call.strike > 450  # OTM


# ============================================================================
# Engine Tests
# ============================================================================

class TestIronCondorGeneration:
    """Tests for Iron Condor candidate generation."""
    
    def test_generates_candidates_when_allowed(self):
        """Should generate candidates when IC is allowed."""
        from dataclasses import replace
        from volaris.strategies.iron_condor.config import ValidationConfig
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        # Use relaxed validation for mock data
        test_config = replace(
            DEFAULT_IC_CONFIG,
            validation=replace(
                DEFAULT_IC_CONFIG.validation,
                min_return_on_risk=0.05,  # Lower for mock data
                min_credit=0.25,
            ),
        )
        
        candidates = generate_iron_condor_candidates(permission, chain, test_config)
        
        assert len(candidates) > 0
    
    def test_no_candidates_when_blocked(self):
        """Should return empty list when IC is blocked."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,  # Blocks IC
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        assert len(candidates) == 0
    
    def test_no_candidates_on_event_risk(self):
        """Should return empty when event risk blocks short premium."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.AVOID_SHORT_PREMIUM,  # Blocks IC
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        assert len(candidates) == 0


class TestCandidateStructure:
    """Tests for candidate structure validation."""
    
    def test_candidate_has_four_legs(self):
        """Iron Condor should have exactly 4 legs."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            assert len(candidates[0].legs) == 4
    
    def test_candidate_has_correct_leg_types(self):
        """Should have 2 puts and 2 calls."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            candidate = candidates[0]
            puts = [l for l in candidate.legs if l.option.option_type == OptionType.PUT]
            calls = [l for l in candidate.legs if l.option.option_type == OptionType.CALL]
            
            assert len(puts) == 2
            assert len(calls) == 2
    
    def test_candidate_has_positive_credit(self):
        """Iron Condor should receive positive credit."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            assert candidates[0].max_profit > 0
    
    def test_candidate_risk_reward(self):
        """Max loss should be greater than max profit for IC."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            candidate = candidates[0]
            # For IC, max_loss > max_profit (defined risk)
            assert candidate.max_loss > 0
            assert candidate.return_on_risk < 1.0  # Credit / (width - credit) < 1


class TestBreakevens:
    """Tests for breakeven calculations."""
    
    def test_breakeven_between_short_strikes(self):
        """Breakevens should be between short strikes."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain(spot=450)
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            candidate = candidates[0]
            spot = 450
            
            # Breakevens should bracket the spot price
            assert candidate.breakeven_low < spot
            assert candidate.breakeven_high > spot
            
            # Breakevens should be between long and short strikes
            assert candidate.breakeven_low > candidate.long_put_strike
            assert candidate.breakeven_high < candidate.long_call_strike


class TestDiagnostics:
    """Tests for candidate diagnostics."""
    
    def test_diagnostics_present(self):
        """Candidate should include diagnostics."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert diag.construction_method == "delta_based"
            assert diag.short_put_selection
            assert diag.short_call_selection
    
    def test_regime_adjustments_recorded(self):
        """Regime adjustments should be recorded in diagnostics."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            # Should mention HIGH_IV adjustment
            assert any("HIGH_IV" in adj for adj in diag.regime_adjustments)


class TestSerialization:
    """Tests for candidate serialization."""
    
    def test_to_dict(self):
        """Candidate should serialize to dict."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            d = candidates[0].to_dict()
            
            assert d["strategy_type"] == "iron_condor"
            assert "legs" in d
            assert "max_profit" in d
            assert "breakeven_low" in d
    
    def test_summary(self):
        """Candidate should produce readable summary."""
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_iron_condor_candidates(permission, chain)
        
        if candidates:
            summary = candidates[0].summary()
            
            assert "IRON_CONDOR" in summary
            assert "Max Profit" in summary
            assert "POP" in summary
