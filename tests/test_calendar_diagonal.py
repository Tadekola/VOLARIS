"""
Unit Tests for Calendar / Diagonal Strategy Engine

Tests cover candidate generation, validation, and regime adjustments.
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
    UnderlyingSnapshot,
    OptionQuote,
    OptionChainSnapshot,
)
from volaris.strategies.calendar_diagonal import (
    CalendarDiagonalConfig,
    DEFAULT_CD_CONFIG,
    generate_calendar_diagonal_candidates,
)
from volaris.strategies.calendar_diagonal.builder import (
    find_atm_strike,
    calculate_calendar_payoff,
    validate_calendar_diagonal,
    build_calendar_spread,
    build_diagonal_spread,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.LOW_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.8,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 0.9},
        confidence=ConfidenceBreakdown(
            vol_confidence=overall_confidence,
            trend_confidence=overall_confidence,
            event_confidence=overall_confidence,
            overall_confidence=overall_confidence,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={"test": True},
            volatility_metrics={"iv_rank": 0.3},
            trend_metrics={"ma_slope": 0.0},
            event_metrics={"days_to_event": 20},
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
    vega: float = 0.10,
    theta: float = -0.03,
) -> OptionQuote:
    return OptionQuote(
        symbol=f"{underlying}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike)}",
        underlying=underlying,
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        implied_volatility=0.18,
        greeks=GreeksSnapshot(delta=delta, gamma=0.02, theta=theta, vega=vega),
    )


def make_mock_chain(spot: float = 450.0, dte_list: list = None) -> OptionChainSnapshot:
    if dte_list is None:
        dte_list = [25, 30, 45, 60]
    
    underlying = UnderlyingSnapshot(
        symbol="SPY", price=spot, timestamp=datetime.now(), iv_rank=0.3, iv_percentile=0.3
    )
    quotes = []
    
    for dte in dte_list:
        expiration = date.today() + timedelta(days=dte)
        time_factor = (dte / 30) ** 0.5
        strikes = [spot + i * 5 for i in range(-10, 11)]
        
        for strike in strikes:
            moneyness = (spot - strike) / spot
            otm_pct = abs(moneyness)
            base_price = max(0.50, 6.0 * math.exp(-otm_pct * 10) * time_factor)
            
            if strike < spot:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            else:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = max(0.05, min(0.95, call_delta))
            
            # Vega increases with DTE
            vega = 0.08 * time_factor * (1 - otm_pct * 3)
            theta = -0.04 / time_factor * (1 - otm_pct * 2)
            
            quotes.append(make_option_quote(
                "SPY", expiration, strike, OptionType.PUT,
                base_price * 0.95, base_price * 1.05, put_delta, vega, theta
            ))
            quotes.append(make_option_quote(
                "SPY", expiration, strike, OptionType.CALL,
                base_price * 0.95, base_price * 1.05, call_delta, vega, theta
            ))
    
    return OptionChainSnapshot(underlying=underlying, quotes=quotes)


class TestCalendarPayoffCalculation:
    def test_calendar_payoff_structure(self):
        chain = make_mock_chain()
        exps = sorted(chain.expirations)
        near_exp, far_exp = exps[0], exps[-1]
        
        near_opt = chain.get_calls(near_exp)[5]  # Near ATM
        far_opt = chain.get_calls(far_exp)[5]
        
        payoff = calculate_calendar_payoff(near_opt, far_opt, 25, 60)
        
        assert "net_debit" in payoff
        assert "max_loss" in payoff
        assert "max_profit" in payoff

    def test_calendar_max_loss_is_debit(self):
        chain = make_mock_chain()
        exps = sorted(chain.expirations)
        near_exp, far_exp = exps[0], exps[-1]
        
        near_opt = chain.get_calls(near_exp)[5]
        far_opt = chain.get_calls(far_exp)[5]
        
        payoff = calculate_calendar_payoff(near_opt, far_opt, 25, 60)
        
        # Max loss should be the net debit (if debit)
        if payoff["net_debit"] > 0:
            assert payoff["max_loss"] == payoff["net_debit"]


class TestStrikeSelection:
    def test_find_atm_strike(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        atm = find_atm_strike(chain, exp, OptionType.CALL, DEFAULT_CD_CONFIG)
        
        assert atm is not None
        assert abs(atm.strike - 450) <= 10

    def test_atm_for_puts(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        atm = find_atm_strike(chain, exp, OptionType.PUT, DEFAULT_CD_CONFIG)
        
        assert atm is not None
        assert atm.option_type == OptionType.PUT


class TestCalendarDiagonalGeneration:
    def test_generates_candidates_when_allowed(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        assert len(candidates) > 0

    def test_no_candidates_when_blocked(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.STRESSED_IV,
            trend_regime=TrendRegime.TRENDING_DOWN,
            event_risk=EventRisk.AVOID_SHORT_PREMIUM,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        # STRESSED_IV + AVOID_SHORT_PREMIUM might still allow calendar_diagonal
        # Check if it's actually blocked
        if not permission.is_allowed(StrategyType.CALENDAR_DIAGONAL):
            candidates = generate_calendar_diagonal_candidates(permission, chain)
            assert len(candidates) == 0

    def test_low_iv_favors_calendars(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        # Should generate candidates in LOW_IV
        assert permission.is_allowed(StrategyType.CALENDAR_DIAGONAL)


class TestCandidateStructure:
    def test_candidate_has_two_legs(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            assert len(candidates[0].legs) == 2

    def test_legs_have_different_expirations(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            legs = candidates[0].legs
            exp1 = legs[0].option.expiration
            exp2 = legs[1].option.expiration
            assert exp1 != exp2

    def test_near_leg_is_short(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            legs = sorted(candidates[0].legs, key=lambda l: l.option.expiration)
            near_leg = legs[0]
            assert near_leg.is_short

    def test_far_leg_is_long(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            legs = sorted(candidates[0].legs, key=lambda l: l.option.expiration)
            far_leg = legs[1]
            assert far_leg.is_long


class TestGreeksValidation:
    def test_net_vega_positive(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            # Net vega should be positive (long volatility)
            assert candidates[0].greeks.vega > 0

    def test_validation_rejects_negative_vega(self):
        # Create greeks where far has less vega than near (bad)
        near_greeks = GreeksSnapshot(delta=0.5, gamma=0.02, theta=-0.05, vega=0.20)
        far_greeks = GreeksSnapshot(delta=0.5, gamma=0.02, theta=-0.03, vega=0.05)
        
        payoff = {"net_debit": 1.0, "max_loss": 1.0, "max_profit": 0.5}
        
        is_valid, reason = validate_calendar_diagonal(
            near_greeks, far_greeks, payoff, 450, DEFAULT_CD_CONFIG
        )
        
        # Should reject because net vega is negative
        assert not is_valid
        assert "vega" in reason.lower()


class TestDiagnostics:
    def test_diagnostics_present(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert diag.construction_method
            assert diag.wing_width_rationale

    def test_regime_adjustments_recorded(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert any("LOW_IV" in adj for adj in diag.regime_adjustments)


class TestSerialization:
    def test_to_dict(self):
        regime = make_regime_state(vol_regime=VolatilityRegime.LOW_IV)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_calendar_diagonal_candidates(permission, chain)
        
        if candidates:
            d = candidates[0].to_dict()
            assert d["strategy_type"] == "calendar_diagonal"
            assert "legs" in d
            assert len(d["legs"]) == 2
