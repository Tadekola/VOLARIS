"""
Unit Tests for Broken-Wing Butterfly Strategy Engine

Tests cover candidate generation, validation, and regime adjustments.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
import math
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
    StrategyCandidate,
)
from volaris.strategies.broken_wing_butterfly import (
    BWBConfig,
    DEFAULT_BWB_CONFIG,
    generate_bwb_candidates,
)
from volaris.strategies.broken_wing_butterfly.config import BWBType
from volaris.strategies.broken_wing_butterfly.builder import (
    find_body_strike,
    find_wing_strike,
    calculate_bwb_payoff,
    validate_bwb_candidate,
    build_put_bwb,
    build_call_bwb,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.NORMAL_IV,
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
    return OptionQuote(
        symbol=f"{underlying}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike)}",
        underlying=underlying,
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        implied_volatility=0.20,
        greeks=GreeksSnapshot(delta=delta, gamma=0.02, theta=-0.05, vega=0.10),
    )


def make_mock_chain(spot: float = 450.0, dte: int = 45) -> OptionChainSnapshot:
    expiration = date.today() + timedelta(days=dte)
    underlying = UnderlyingSnapshot(
        symbol="SPY", price=spot, timestamp=datetime.now(), iv_rank=0.5, iv_percentile=0.5
    )
    quotes = []
    strikes = [spot + i * 5 for i in range(-20, 21)]
    
    for strike in strikes:
        moneyness = (spot - strike) / spot
        otm_pct = abs(moneyness)
        base_price = max(0.30, 8.0 * math.exp(-otm_pct * 15))
        
        if strike < spot:
            put_delta = -0.5 + moneyness * 3
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = 0.5 + moneyness * 3
            call_delta = max(0.05, min(0.95, call_delta))
        else:
            put_delta = -0.5 + moneyness * 3
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = 0.5 + moneyness * 3
            call_delta = max(0.05, min(0.95, call_delta))
        
        quotes.append(make_option_quote("SPY", expiration, strike, OptionType.PUT,
                                        base_price * 0.95, base_price * 1.05, put_delta))
        quotes.append(make_option_quote("SPY", expiration, strike, OptionType.CALL,
                                        base_price * 0.95, base_price * 1.05, call_delta))
    
    return OptionChainSnapshot(underlying=underlying, quotes=quotes)


class TestBWBPayoffCalculation:
    def test_put_bwb_payoff_structure(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        puts = chain.get_puts(exp)
        
        near_wing = next(p for p in puts if p.strike == 440)
        body = next(p for p in puts if p.strike == 435)
        broken_wing = next(p for p in puts if p.strike == 425)
        
        payoff = calculate_bwb_payoff(near_wing, body, broken_wing, BWBType.PUT_BWB)
        
        assert "max_profit" in payoff
        assert "max_loss" in payoff
        assert "net_cost" in payoff
        assert payoff["near_width"] == 5.0
        assert payoff["broken_width"] == 10.0

    def test_broken_wing_wider_than_near(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        puts = chain.get_puts(exp)
        
        near_wing = next(p for p in puts if p.strike == 440)
        body = next(p for p in puts if p.strike == 435)
        broken_wing = next(p for p in puts if p.strike == 425)
        
        payoff = calculate_bwb_payoff(near_wing, body, broken_wing, BWBType.PUT_BWB)
        
        assert payoff["broken_width"] > payoff["near_width"]


class TestBWBStrikeSelection:
    def test_find_body_strike_put(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        body = find_body_strike(chain, exp, OptionType.PUT, 0.30, DEFAULT_BWB_CONFIG)
        
        assert body is not None
        assert body.option_type == OptionType.PUT
        assert body.strike < 450

    def test_find_body_strike_call(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        body = find_body_strike(chain, exp, OptionType.CALL, 0.30, DEFAULT_BWB_CONFIG)
        
        assert body is not None
        assert body.option_type == OptionType.CALL
        assert body.strike > 450

    def test_find_wing_strike_above(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        wing = find_wing_strike(chain, exp, OptionType.PUT, 435, 5.0, "above")
        
        assert wing is not None
        assert wing.strike >= 440

    def test_find_wing_strike_below(self):
        chain = make_mock_chain(spot=450)
        exp = chain.expirations[0]
        
        wing = find_wing_strike(chain, exp, OptionType.PUT, 435, 10.0, "below")
        
        assert wing is not None
        assert wing.strike <= 425


class TestBWBGeneration:
    def test_generates_candidates_when_allowed(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        test_config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.10),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=5.0),
        )
        
        candidates = generate_bwb_candidates(permission, chain, test_config)
        
        assert len(candidates) > 0

    def test_no_candidates_when_blocked(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.LOW_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.NORMAL,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_bwb_candidates(permission, chain)
        
        assert len(candidates) == 0

    def test_no_candidates_on_event_risk(self):
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
            event_risk=EventRisk.AVOID_SHORT_PREMIUM,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        candidates = generate_bwb_candidates(permission, chain)
        
        assert len(candidates) == 0


class TestBWBCandidateStructure:
    def test_candidate_has_three_legs(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        test_config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.10),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=5.0),
        )
        
        candidates = generate_bwb_candidates(permission, chain, test_config)
        
        if candidates:
            assert len(candidates[0].legs) == 3

    def test_candidate_has_correct_quantities(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        test_config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.10),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=5.0),
        )
        
        candidates = generate_bwb_candidates(permission, chain, test_config)
        
        if candidates:
            legs = candidates[0].legs
            long_count = sum(1 for l in legs if l.is_long)
            short_count = sum(l.quantity for l in legs if l.is_short)
            
            assert long_count == 2
            assert short_count == 2


class TestBWBValidation:
    def test_rejects_excessive_debit(self):
        payoff = {
            "max_profit": 5.0,
            "max_loss": 5.0,
            "near_width": 5.0,
            "broken_width": 10.0,
        }
        
        is_valid, reason = validate_bwb_candidate(payoff, 2.0, DEFAULT_BWB_CONFIG, "normal_iv")
        
        assert not is_valid
        assert "debit" in reason.lower()

    def test_rejects_poor_loss_ratio(self):
        from dataclasses import replace
        
        config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, max_loss_ratio=2.0),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=10.0),
        )
        
        payoff = {
            "max_profit": 1.0,
            "max_loss": 10.0,
            "near_width": 5.0,
            "broken_width": 10.0,
        }
        
        is_valid, reason = validate_bwb_candidate(payoff, 0.0, config, "normal_iv")
        
        assert not is_valid
        assert "ratio" in reason.lower()


class TestBWBDiagnostics:
    def test_diagnostics_present(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        test_config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.10),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=5.0),
        )
        
        candidates = generate_bwb_candidates(permission, chain, test_config)
        
        if candidates:
            diag = candidates[0].diagnostics
            assert "bwb" in diag.construction_method
            assert diag.wing_width_rationale


class TestBWBSerialization:
    def test_to_dict(self):
        from dataclasses import replace
        
        regime = make_regime_state(
            vol_regime=VolatilityRegime.HIGH_IV,
            trend_regime=TrendRegime.RANGE_BOUND,
        )
        permission = permission_from_regime(regime)
        chain = make_mock_chain()
        
        test_config = replace(
            DEFAULT_BWB_CONFIG,
            validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.10),
            cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=5.0),
        )
        
        candidates = generate_bwb_candidates(permission, chain, test_config)
        
        if candidates:
            d = candidates[0].to_dict()
            assert d["strategy_type"] == "broken_wing_butterfly"
            assert "legs" in d
            assert "max_profit" in d
