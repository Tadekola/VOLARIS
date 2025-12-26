"""
Calendar / Diagonal Strategy Engine Example

Demonstrates how the calendar/diagonal engine generates candidates
based on PermissionState and option chain data.
"""

import sys
import os
import math

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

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
    generate_calendar_diagonal_candidates,
    DEFAULT_CD_CONFIG,
)


def make_regime_state(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
    overall_confidence: float = 0.8,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={
            "vol": 1.0, "trend": 1.0,
            "event": 1.0 if event_risk == EventRisk.NORMAL else 0.5,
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
            inputs_summary={"source": "mock"},
            volatility_metrics={"iv_rank": 0.25},
            trend_metrics={"ma_slope": 0.01},
            event_metrics={"days_to_event": 20},
            volatility_reasoning=f"Mock {vol_regime.value}",
            trend_reasoning=f"Mock {trend_regime.value}",
            event_reasoning=f"Mock {event_risk.value}",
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
    vega: float,
    theta: float,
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
        volume=500,
        open_interest=2000,
        greeks=GreeksSnapshot(delta=delta, gamma=0.02, theta=theta, vega=vega),
    )


def generate_realistic_chain(
    symbol: str = "SPY",
    spot: float = 450.0,
    iv_level: float = 0.18,
    dte_list: list = None,
) -> OptionChainSnapshot:
    if dte_list is None:
        dte_list = [25, 30, 45, 60, 75]
    
    underlying = UnderlyingSnapshot(
        symbol=symbol, price=spot, timestamp=datetime.now(),
        iv_rank=0.25, iv_percentile=0.30,
    )
    
    quotes = []
    
    for dte in dte_list:
        expiration = date.today() + timedelta(days=dte)
        time_factor = (dte / 30) ** 0.5
        strikes = sorted(set(round((spot * (1 + pct)) / 5) * 5 for pct in [i * 0.01 for i in range(-10, 11)]))
        
        for strike in strikes:
            moneyness = (spot - strike) / spot
            otm_pct = abs(moneyness)
            base_price = max(0.50, 7.0 * math.exp(-otm_pct * 10) * time_factor * (iv_level / 0.18))
            
            if strike < spot:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            else:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = max(0.05, min(0.95, call_delta))
            
            # Greeks vary with DTE
            vega = 0.10 * time_factor * (1 - otm_pct * 3)
            theta = -0.035 / time_factor * (1 - otm_pct * 2)
            
            spread = 0.02 + 0.02 * otm_pct
            
            quotes.append(make_option_quote(
                symbol, expiration, strike, OptionType.PUT,
                base_price * (1 - spread), base_price * (1 + spread),
                put_delta, max(0.01, vega), theta
            ))
            quotes.append(make_option_quote(
                symbol, expiration, strike, OptionType.CALL,
                base_price * (1 - spread), base_price * (1 + spread),
                call_delta, max(0.01, vega), theta
            ))
    
    return OptionChainSnapshot(underlying=underlying, quotes=quotes)


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Calendar / Diagonal Strategy Engine — Examples")
    print("=" * 70)
    
    # Example 1: LOW_IV favors calendars
    print_separator()
    print("EXAMPLE 1: LOW_IV Favors Calendars")
    print("          LOW_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime1 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission1 = permission_from_regime(regime1)
    chain1 = generate_realistic_chain(spot=450.0, iv_level=0.15)
    
    print(f"\nUnderlying: SPY @ ${chain1.underlying.price:.2f}")
    print(f"IV Level: 15% (LOW_IV regime)")
    print(f"Calendar/Diagonal Allowed: {permission1.is_allowed(StrategyType.CALENDAR_DIAGONAL)}")
    
    candidates1 = generate_calendar_diagonal_candidates(permission1, chain1)
    
    print(f"\nGenerated {len(candidates1)} candidate(s)")
    
    if candidates1:
        c = candidates1[0]
        print(f"\n{c.summary()}")
        
        # Show leg details
        print("\nLeg Details:")
        for i, leg in enumerate(c.legs):
            exp = leg.option.expiration
            dte = (exp - date.today()).days
            side = "Short" if leg.is_short else "Long"
            print(f"  Leg {i+1}: {side} {leg.option.option_type.value} @ ${leg.option.strike} ({dte} DTE)")
    
    # Example 2: TRENDING favors diagonals
    print_separator()
    print("EXAMPLE 2: TRENDING_UP Favors Bullish Diagonals")
    print("          LOW_IV + TRENDING_UP + NORMAL")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission2 = permission_from_regime(regime2)
    chain2 = generate_realistic_chain(spot=450.0, iv_level=0.16)
    
    print(f"\nUnderlying: SPY @ ${chain2.underlying.price:.2f}")
    print(f"Trend: TRENDING_UP")
    
    candidates2 = generate_calendar_diagonal_candidates(permission2, chain2)
    
    print(f"\nGenerated {len(candidates2)} candidate(s)")
    
    for i, c in enumerate(candidates2[:2]):
        print(f"\n--- Candidate {i+1}: {c.diagnostics.construction_method} ---")
        legs = sorted(c.legs, key=lambda l: l.option.expiration)
        near = legs[0]
        far = legs[1]
        print(f"Near: {near.option.expiration} @ ${near.option.strike} ({near.side.value})")
        print(f"Far:  {far.option.expiration} @ ${far.option.strike} ({far.side.value})")
        print(f"Max Profit: ${c.max_profit:.2f} | Max Loss: ${c.max_loss:.2f}")
        print(f"Net Vega: {c.greeks.vega:+.3f} | Net Theta: {c.greeks.theta:+.3f}")
    
    # Example 3: HIGH_IV reduces calendar allocation
    print_separator()
    print("EXAMPLE 3: HIGH_IV Reduces Calendar Attractiveness")
    print("          HIGH_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime3 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission3 = permission_from_regime(regime3)
    chain3 = generate_realistic_chain(spot=450.0, iv_level=0.28)
    
    print(f"\nUnderlying: SPY @ ${chain3.underlying.price:.2f}")
    print(f"IV Level: 28% (HIGH_IV regime)")
    print(f"Calendar/Diagonal Allowed: {permission3.is_allowed(StrategyType.CALENDAR_DIAGONAL)}")
    
    # Check constraints
    if permission3.is_allowed(StrategyType.CALENDAR_DIAGONAL):
        constraints = permission3.get_constraints(StrategyType.CALENDAR_DIAGONAL)
        print(f"Max Allocation: {constraints.max_alloc_pct:.1%} (reduced in HIGH_IV)")
    
    candidates3 = generate_calendar_diagonal_candidates(permission3, chain3)
    print(f"\nGenerated {len(candidates3)} candidate(s)")
    
    if candidates3:
        print("Note: Calendars less attractive in HIGH_IV (vega is expensive)")
    
    # Example 4: Multiple expiration pairs
    print_separator()
    print("EXAMPLE 4: Detailed Candidate Comparison")
    print("-" * 50)
    
    regime4 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission4 = permission_from_regime(regime4)
    chain4 = generate_realistic_chain(spot=450.0, iv_level=0.20, dte_list=[25, 30, 35, 50, 60, 70])
    
    print(f"\nAvailable expirations: {[str(e) for e in sorted(chain4.expirations)]}")
    
    candidates4 = generate_calendar_diagonal_candidates(permission4, chain4)
    
    print(f"\nGenerated {len(candidates4)} candidate(s)")
    
    for i, c in enumerate(candidates4[:4]):
        legs = sorted(c.legs, key=lambda l: l.option.expiration)
        near_dte = (legs[0].option.expiration - date.today()).days
        far_dte = (legs[1].option.expiration - date.today()).days
        
        print(f"\n--- Candidate {i+1} ---")
        print(f"Type: {c.diagnostics.construction_method}")
        print(f"DTE: {near_dte} / {far_dte} (gap: {far_dte - near_dte} days)")
        print(f"Strikes: ${legs[0].option.strike} / ${legs[1].option.strike}")
        print(f"Debit: ${c.max_loss:.2f} | Profit Target: ${c.max_profit:.2f}")
        print(f"Vega: {c.greeks.vega:+.3f} | Theta: {c.greeks.theta:+.3f}")
    
    # Example 5: Serialization
    print_separator()
    print("EXAMPLE 5: JSON Serialization")
    print("-" * 50)
    
    if candidates1:
        import json
        d = candidates1[0].to_dict()
        json_str = json.dumps(d, indent=2, default=str)
        print("\nCandidate as JSON (truncated):")
        print(json_str[:700] + "..." if len(json_str) > 700 else json_str)
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
