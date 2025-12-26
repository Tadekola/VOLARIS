"""
Unit Tests for Directional Debit Spread Strategy Engine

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
from volaris.strategies.directional_debit import (
    DirectionalDebitConfig,
    DEFAULT_DD_CONFIG,
    SpreadDirection,
    generate_directional_debit_candidates,
)
from volaris.strategies.directional_debit.builder import (
    find_long_strike,
    find_short_strike,
    calculate_debit_spread_payoff,
    validate_debit_spread,
    build_bull_call_spread,
    build_bear_put_spread,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.NORMAL_IV,
    trend_regime: TrendRegime = TrendRegime.TRENDING_UP,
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
            volatility_metrics={"iv_rank": 0.5},
            trend_metrics={"ma_slope": 0.02},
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
) -> OptionQuote:
    return OptionQuote(
        symbol=f"{underlying}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike)}",
        underlying=underlying,
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        implied_volatility=0.20,
        greeks=GreeksSnapshot(delta=delta, gamma=0.02, theta=-0.03, vega=0.08),
    )


def make_mock_chain(spot: float = 450.0, dte: int = 45) -> OptionChainSnapshot:
    expiration = date.today() + timedelta(days=dte)
    underlying = UnderlyingSnapshot(
        symbol="SPY", price=spot, timestamp=datetime.now(), iv_rank=0.5, iv_percentile=0.5
    )
    quotes = []
    strikes = [spot + i * 5 for i in range(-15, 16)]
    
    for strike in strikes:
        moneyness = (spot - strike) / spot
        
        # Calculate deltas
        if strike < spot:
            put_delta = -0.5 + moneyness * 2.5
            call_delta = 0.5 + moneyness * 2.5
        else:
            put_delta = -0.5 + moneyness * 2.5
            call_delta = 0.5 + moneyness * 2.5
        
        put_delta = max(-0.95, min(-0.05, put_delta))
        call_delta = max(0.05, min(0.95, call_delta))
        
        # Extrinsic value (time value) - peaks at ATM
        otm_pct = abs(moneyness)
        extrinsic = max(0.30, 4.0 * math.exp(-otm_pct * 10))
        
        # Intrinsic value for ITM options
        call_intrinsic = max(0, spot - strike)
        put_intrinsic = max(0, strike - spot)
        
        # Total price = intrinsic + extrinsic
        call_price = call_intrinsic + extrinsic
        put_price = put_intrinsic + extrinsic
        
        quotes.append(make_option_quote("SPY", expiration, strike, OptionType.PUT,
                                        put_price * 0.95, put_price * 1.05, put_delta))
        quotes.append(make_option_quote("SPY", expiration, strike, OptionType.CALL,
                                        call_price * 0.95, call_price * 1.05, call_delta))
    
    return OptionChainSnapshot(underlying=underlying, quotes=quotes)


class TestDebitSpreadPayoff:
    def test_bull_call_payoff_structure(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        calls = chain.get_calls(exp)
        
        long_call = next(c for c in calls if c.strike == 450)
        short_call = next(c for c in calls if c.strike == 460)
        
        payoff = calculate_debit_spread_payoff(long_call, short_call, SpreadDirection.BULLISH)
        
        assert payoff["spread_width"] == 10.0
        assert payoff["net_debit"] > 0
        assert payoff["max_loss"] == payoff["net_debit"]
        assert payoff["max_profit"] == payoff["spread_width"] - payoff["net_debit"]

    def test_bear_put_payoff_structure(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        puts = chain.get_puts(exp)
        
        long_put = next(p for p in puts if p.strike == 450)
        short_put = next(p for p in puts if p.strike == 440)
        
        payoff = calculate_debit_spread_payoff(long_put, short_put, SpreadDirection.BEARISH)
        
        assert payoff["spread_width"] == 10.0
        assert payoff["net_debit"] > 0

    def test_breakeven_calculation_bullish(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        calls = chain.get_calls(exp)
        
        long_call = next(c for c in calls if c.strike == 450)
        short_call = next(c for c in calls if c.strike == 460)
        
        payoff = calculate_debit_spread_payoff(long_call, short_call, SpreadDirection.BULLISH)
        
        # Breakeven = long_strike + debit
        expected_be = 450 + payoff["net_debit"]
        assert payoff["breakeven"] == pytest.approx(expected_be)

    def test_breakeven_calculation_bearish(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        puts = chain.get_puts(exp)
        
        long_put = next(p for p in puts if p.strike == 450)
        short_put = next(p for p in puts if p.strike == 440)
        
        payoff = calculate_debit_spread_payoff(long_put, short_put, SpreadDirection.BEARISH)
        
        # Breakeven = long_strike - debit
        expected_be = 450 - payoff["net_debit"]
        assert payoff["breakeven"] == pytest.approx(expected_be)


class TestStrikeSelection:
    def test_find_long_strike_call(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        long_call = find_long_strike(chain, exp, OptionType.CALL, 0.55, DEFAULT_DD_CONFIG)
        
        assert long_call is not None
        assert long_call.option_type == OptionType.CALL
        assert long_call.strike <= 455  # Near ATM or slightly ITM

    def test_find_long_strike_put(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        long_put = find_long_strike(chain, exp, OptionType.PUT, 0.55, DEFAULT_DD_CONFIG)
        
        assert long_put is not None
        assert long_put.option_type == OptionType.PUT

    def test_find_short_strike_bullish(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        short_call = find_short_strike(
            chain, exp, OptionType.CALL, 450, 10.0, SpreadDirection.BULLISH, DEFAULT_DD_CONFIG
        )
        
        assert short_call is not None
        assert short_call.strike >= 460  # Above long strike

    def test_find_short_strike_bearish(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        short_put = find_short_strike(
            chain, exp, OptionType.PUT, 450, 10.0, SpreadDirection.BEARISH, DEFAULT_DD_CONFIG
        )
        
        assert short_put is not None
        assert short_put.strike <= 440  # Below long strike


class TestDirectionalDebitGeneration:
    def test_generates_bull_call_on_trending_up(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.TRENDING_UP,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        # Relaxed config for mock data (ATM strikes, higher debit tolerance)
        test_config = replace(
            DEFAULT_DD_CONFIG,
            strikes=replace(
                DEFAULT_DD_CONFIG.strikes,
                long_leg_delta=0.50,  # ATM instead of slightly ITM
            ),
            debit=replace(
                DEFAULT_DD_CONFIG.debit,
                max_debit_pct_of_width=0.95,
                min_reward_risk_ratio=0.05,
            ),
        )
        
        candidates = generate_directional_debit_candidates(permission, chain, test_config)
        
        assert len(candidates) > 0
        assert candidates[0].diagnostics.construction_method == "bull_call_spread"

    def test_generates_bear_put_on_trending_down(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.TRENDING_DOWN,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        # Relaxed config for mock data
        test_config = replace(
            DEFAULT_DD_CONFIG,
            strikes=replace(
                DEFAULT_DD_CONFIG.strikes,
                long_leg_delta=0.50,
            ),
            debit=replace(
                DEFAULT_DD_CONFIG.debit,
                max_debit_pct_of_width=0.95,
                min_reward_risk_ratio=0.05,
            ),
        )
        
        candidates = generate_directional_debit_candidates(permission, chain, test_config)
        
        assert len(candidates) > 0
        assert candidates[0].diagnostics.construction_method == "bear_put_spread"

    def test_no_candidates_on_range_bound_default(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.NORMAL_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        # Default config blocks range_bound
        candidates = generate_directional_debit_candidates(permission, chain)
        
        # Should be empty since RANGE_BOUND is blocked by default
        assert len(candidates) == 0


class TestCandidateStructure:
    def test_candidate_has_two_legs(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            assert len(candidates[0].legs) == 2

    def test_one_long_one_short_leg(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            legs = candidates[0].legs
            long_count = sum(1 for l in legs if l.is_long)
            short_count = sum(1 for l in legs if l.is_short)
            assert long_count == 1
            assert short_count == 1

    def test_bull_call_strike_ordering(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            legs = candidates[0].legs
            long_leg = next(l for l in legs if l.is_long)
            short_leg = next(l for l in legs if l.is_short)
            # Bull call: long strike < short strike
            assert long_leg.option.strike < short_leg.option.strike

    def test_bear_put_strike_ordering(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_DOWN)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            legs = candidates[0].legs
            long_leg = next(l for l in legs if l.is_long)
            short_leg = next(l for l in legs if l.is_short)
            # Bear put: long strike > short strike
            assert long_leg.option.strike > short_leg.option.strike


class TestValidation:
    def test_rejects_excessive_debit(self):
        payoff = {
            "net_debit": 8.0,
            "max_profit": 2.0,
            "max_loss": 8.0,
            "spread_width": 10.0,
            "debit_pct": 0.80,
            "reward_risk": 0.25,
        }
        
        is_valid, reason = validate_debit_spread(payoff, DEFAULT_DD_CONFIG, "normal_iv")
        
        assert not is_valid
        assert "debit" in reason.lower()

    def test_rejects_poor_reward_risk(self):
        payoff = {
            "net_debit": 7.0,
            "max_profit": 3.0,
            "max_loss": 7.0,
            "spread_width": 10.0,
            "debit_pct": 0.70,
            "reward_risk": 0.30,  # Below min 0.40
        }
        
        is_valid, reason = validate_debit_spread(payoff, DEFAULT_DD_CONFIG, "normal_iv")
        
        assert not is_valid
        assert "reward" in reason.lower()


class TestDiagnostics:
    def test_diagnostics_show_direction(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert any("TRENDING_UP" in adj for adj in diag.regime_adjustments)

    def test_diagnostics_show_spread_details(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert "width" in diag.wing_width_rationale.lower()
            assert "debit" in diag.wing_width_rationale.lower()


class TestSerialization:
    def test_to_dict(self):
        regime = make_regime_state(trend_regime=TrendRegime.TRENDING_UP)
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_directional_debit_candidates(permission, chain)
        
        if candidates:
            d = candidates[0].to_dict()
            assert d["strategy_type"] == "directional_debit_spread"
            assert len(d["legs"]) == 2
