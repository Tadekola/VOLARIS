"""
Directional Debit Spread Strategy Engine Example

Demonstrates how the directional debit engine generates candidates
based on PermissionState, RegimeState trend, and option chain data.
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
from volaris.strategies.directional_debit import (
    generate_directional_debit_candidates,
    DirectionalDebitConfig,
    DEFAULT_DD_CONFIG,
    SpreadDirection,
)
from dataclasses import replace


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
            volatility_metrics={"iv_rank": 0.5},
            trend_metrics={"ma_slope": 0.02},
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
        volume=500,
        open_interest=2000,
        greeks=GreeksSnapshot(delta=delta, gamma=0.02, theta=-0.03, vega=0.08),
    )


def generate_realistic_chain(
    symbol: str = "SPY",
    spot: float = 450.0,
    iv_level: float = 0.20,
    dte_list: list = None,
) -> OptionChainSnapshot:
    if dte_list is None:
        dte_list = [30, 45, 60]
    
    underlying = UnderlyingSnapshot(
        symbol=symbol, price=spot, timestamp=datetime.now(),
        iv_rank=0.5, iv_percentile=0.5,
    )
    
    quotes = []
    
    for dte in dte_list:
        expiration = date.today() + timedelta(days=dte)
        time_factor = (dte / 30) ** 0.5
        strikes = sorted(set(round((spot * (1 + pct)) / 5) * 5 for pct in [i * 0.01 for i in range(-12, 13)]))
        
        for strike in strikes:
            moneyness = (spot - strike) / spot
            otm_pct = abs(moneyness)
            base_price = max(0.50, 8.0 * math.exp(-otm_pct * 12) * time_factor * (iv_level / 0.20))
            
            if strike < spot:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            else:
                put_delta = -0.5 + moneyness * 2.5
                call_delta = 0.5 + moneyness * 2.5
            
            put_delta = max(-0.95, min(-0.05, put_delta))
            call_delta = max(0.05, min(0.95, call_delta))
            
            spread = 0.02 + 0.02 * otm_pct
            
            quotes.append(make_option_quote(
                symbol, expiration, strike, OptionType.PUT,
                base_price * (1 - spread), base_price * (1 + spread), put_delta
            ))
            quotes.append(make_option_quote(
                symbol, expiration, strike, OptionType.CALL,
                base_price * (1 - spread), base_price * (1 + spread), call_delta
            ))
    
    return OptionChainSnapshot(underlying=underlying, quotes=quotes)


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Directional Debit Spread Strategy Engine — Examples")
    print("=" * 70)
    
    # Example 1: TRENDING_UP generates Bull Call Spreads
    print_separator()
    print("EXAMPLE 1: TRENDING_UP Generates Bull Call Spreads")
    print("          NORMAL_IV + TRENDING_UP + NORMAL")
    print("-" * 50)
    
    regime1 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission1 = permission_from_regime(regime1)
    chain1 = generate_realistic_chain(spot=450.0, iv_level=0.20)
    
    print(f"\nUnderlying: SPY @ ${chain1.underlying.price:.2f}")
    print(f"Trend: TRENDING_UP (bullish)")
    print(f"Directional Debit Allowed: {permission1.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)}")
    
    # Relaxed config for demo (works with simplified pricing)
    demo_config = replace(
        DEFAULT_DD_CONFIG,
        strikes=replace(DEFAULT_DD_CONFIG.strikes, long_leg_delta=0.50),
        debit=replace(DEFAULT_DD_CONFIG.debit, max_debit_pct_of_width=0.95, min_reward_risk_ratio=0.05),
    )
    
    candidates1 = generate_directional_debit_candidates(permission1, chain1, demo_config)
    
    print(f"\nGenerated {len(candidates1)} candidate(s)")
    
    if candidates1:
        c = candidates1[0]
        print(f"\n{c.summary()}")
        
        print("\nLeg Details:")
        for leg in c.legs:
            side = "Long" if leg.is_long else "Short"
            print(f"  {side} {leg.option.option_type.value} @ ${leg.option.strike} "
                  f"(mid: ${leg.option.mid:.2f})")
    
    # Example 2: TRENDING_DOWN generates Bear Put Spreads
    print_separator()
    print("EXAMPLE 2: TRENDING_DOWN Generates Bear Put Spreads")
    print("          NORMAL_IV + TRENDING_DOWN + NORMAL")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.TRENDING_DOWN,
        event_risk=EventRisk.NORMAL,
    )
    permission2 = permission_from_regime(regime2)
    chain2 = generate_realistic_chain(spot=450.0, iv_level=0.22)
    
    print(f"\nUnderlying: SPY @ ${chain2.underlying.price:.2f}")
    print(f"Trend: TRENDING_DOWN (bearish)")
    
    candidates2 = generate_directional_debit_candidates(permission2, chain2, demo_config)
    
    print(f"\nGenerated {len(candidates2)} candidate(s)")
    
    if candidates2:
        c = candidates2[0]
        print(f"\nStrategy: {c.diagnostics.construction_method}")
        legs = c.legs
        long_leg = next(l for l in legs if l.is_long)
        short_leg = next(l for l in legs if l.is_short)
        print(f"Long Put: ${long_leg.option.strike}")
        print(f"Short Put: ${short_leg.option.strike}")
        print(f"Spread Width: ${abs(long_leg.option.strike - short_leg.option.strike):.0f}")
        print(f"Max Profit: ${c.max_profit:.2f}")
        print(f"Max Loss: ${c.max_loss:.2f}")
        print(f"Breakeven: ${c.breakeven_low:.2f}")
    
    # Example 3: RANGE_BOUND blocks by default
    print_separator()
    print("EXAMPLE 3: RANGE_BOUND Blocks Directional Spreads")
    print("          NORMAL_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime3 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission3 = permission_from_regime(regime3)
    
    print(f"\nTrend: RANGE_BOUND (no clear direction)")
    print(f"Directional Debit Allowed: {permission3.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD)}")
    
    candidates3 = generate_directional_debit_candidates(permission3, chain1, demo_config)
    
    print(f"\nGenerated {len(candidates3)} candidate(s)")
    print("Result: No candidates — RANGE_BOUND blocks directional by default")
    
    # Example 4: LOW_IV allows wider spreads
    print_separator()
    print("EXAMPLE 4: LOW_IV Allows Wider Spreads (Cheaper Convexity)")
    print("          LOW_IV + TRENDING_UP + NORMAL")
    print("-" * 50)
    
    regime4 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission4 = permission_from_regime(regime4)
    chain4 = generate_realistic_chain(spot=450.0, iv_level=0.14)
    
    print(f"\nUnderlying: SPY @ ${chain4.underlying.price:.2f}")
    print(f"IV Level: 14% (LOW_IV)")
    
    candidates4 = generate_directional_debit_candidates(permission4, chain4, demo_config)
    
    print(f"\nGenerated {len(candidates4)} candidate(s)")
    
    if candidates4:
        c = candidates4[0]
        legs = c.legs
        long_leg = next(l for l in legs if l.is_long)
        short_leg = next(l for l in legs if l.is_short)
        width = abs(long_leg.option.strike - short_leg.option.strike)
        print(f"\nSpread Width: ${width:.0f} (wider in LOW_IV)")
        print(f"Max Profit: ${c.max_profit:.2f}")
        print(f"Max Loss: ${c.max_loss:.2f}")
        print(f"Reward/Risk: {c.max_profit / c.max_loss:.2f}")
        
        # Check regime adjustments
        for adj in c.diagnostics.regime_adjustments:
            if "LOW_IV" in adj:
                print(f"\nRegime Note: {adj}")
    
    # Example 5: Multiple candidates comparison
    print_separator()
    print("EXAMPLE 5: Multiple Expiration Candidates")
    print("-" * 50)
    
    regime5 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission5 = permission_from_regime(regime5)
    chain5 = generate_realistic_chain(spot=450.0, iv_level=0.20, dte_list=[35, 45, 55])
    
    candidates5 = generate_directional_debit_candidates(permission5, chain5, demo_config)
    
    print(f"\nGenerated {len(candidates5)} candidate(s) across expirations")
    
    for i, c in enumerate(candidates5[:3]):
        print(f"\n--- Candidate {i+1}: {c.expiration} ({c.days_to_expiration} DTE) ---")
        legs = c.legs
        long_leg = next(l for l in legs if l.is_long)
        short_leg = next(l for l in legs if l.is_short)
        print(f"Structure: Long ${long_leg.option.strike} / Short ${short_leg.option.strike}")
        print(f"Debit: ${c.max_loss:.2f} | Max Profit: ${c.max_profit:.2f}")
        print(f"Reward/Risk: {c.max_profit / c.max_loss:.1%}")
        print(f"Delta: {c.greeks.delta:+.3f} | Theta: {c.greeks.theta:+.3f}")
    
    # Example 6: JSON Serialization
    print_separator()
    print("EXAMPLE 6: JSON Serialization")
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
