"""
Broken-Wing Butterfly Strategy Engine Example

Demonstrates how the BWB engine generates candidates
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
from volaris.strategies.broken_wing_butterfly import (
    generate_bwb_candidates,
    DEFAULT_BWB_CONFIG,
)
from volaris.strategies.broken_wing_butterfly.config import BWBType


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
            "vol": 1.0,
            "trend": 1.0,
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
            volatility_metrics={"iv_rank": 0.6},
            trend_metrics={"ma_slope": 0.0},
            event_metrics={"days_to_event": 15},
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
        implied_volatility=0.22,
        volume=500,
        open_interest=2000,
        greeks=GreeksSnapshot(
            delta=delta,
            gamma=0.02 * (1 - abs(delta)),
            theta=-0.04,
            vega=0.08,
        ),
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
        symbol=symbol,
        price=spot,
        timestamp=datetime.now(),
        iv_rank=0.5 if iv_level < 0.25 else 0.7,
        iv_percentile=0.5 if iv_level < 0.25 else 0.7,
    )
    
    quotes = []
    
    for dte in dte_list:
        expiration = date.today() + timedelta(days=dte)
        time_factor = (dte / 365) ** 0.5
        strikes = sorted(set(round((spot * (1 + pct)) / 5) * 5 for pct in [i * 0.01 for i in range(-15, 16)]))
        
        for strike in strikes:
            moneyness = (spot - strike) / spot
            otm_pct = abs(moneyness)
            base_price = max(0.30, 8.0 * math.exp(-otm_pct * 12) * time_factor * (iv_level / 0.20))
            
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
    print("VOLARIS Broken-Wing Butterfly Strategy Engine — Examples")
    print("=" * 70)
    
    # Relaxed config for demo
    from dataclasses import replace
    demo_config = replace(
        DEFAULT_BWB_CONFIG,
        validation=replace(DEFAULT_BWB_CONFIG.validation, min_max_profit=0.50, max_loss_ratio=10.0),
        cost=replace(DEFAULT_BWB_CONFIG.cost, max_debit=3.0),
    )
    
    # Example 1: Ideal conditions
    print_separator()
    print("EXAMPLE 1: Ideal Conditions for BWB")
    print("          HIGH_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime1 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission1 = permission_from_regime(regime1)
    chain1 = generate_realistic_chain(spot=450.0, iv_level=0.25)
    
    print(f"\nUnderlying: SPY @ ${chain1.underlying.price:.2f}")
    print(f"BWB Allowed: {permission1.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)}")
    
    candidates1 = generate_bwb_candidates(permission1, chain1, demo_config)
    
    print(f"\nGenerated {len(candidates1)} candidate(s)")
    
    if candidates1:
        c = candidates1[0]
        print(f"\n{c.summary()}")
    
    # Example 2: LOW_IV blocks BWB
    print_separator()
    print("EXAMPLE 2: Low IV Blocks BWB")
    print("          LOW_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission2 = permission_from_regime(regime2)
    chain2 = generate_realistic_chain(spot=450.0, iv_level=0.12)
    
    print(f"\nBWB Allowed: {permission2.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)}")
    
    candidates2 = generate_bwb_candidates(permission2, chain2, demo_config)
    print(f"Generated {len(candidates2)} candidate(s)")
    print("Result: No candidates — premium too cheap")
    
    # Example 3: Event risk blocks
    print_separator()
    print("EXAMPLE 3: Event Risk Blocks BWB")
    print("          HIGH_IV + RANGE_BOUND + AVOID_SHORT_PREMIUM")
    print("-" * 50)
    
    regime3 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.AVOID_SHORT_PREMIUM,
    )
    permission3 = permission_from_regime(regime3)
    
    print(f"\nBWB Allowed: {permission3.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY)}")
    
    candidates3 = generate_bwb_candidates(permission3, chain1, demo_config)
    print(f"Generated {len(candidates3)} candidate(s)")
    print("Result: No candidates — event blocks short premium")
    
    # Example 4: Multiple candidates
    print_separator()
    print("EXAMPLE 4: Detailed Candidate Analysis")
    print("-" * 50)
    
    regime4 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission4 = permission_from_regime(regime4)
    chain4 = generate_realistic_chain(spot=450.0, iv_level=0.20, dte_list=[35, 45, 55])
    
    candidates4 = generate_bwb_candidates(permission4, chain4, demo_config)
    
    print(f"\nGenerated {len(candidates4)} candidate(s)")
    
    for i, c in enumerate(candidates4[:3]):
        print(f"\n--- Candidate {i+1} ---")
        print(f"Expiration: {c.expiration} ({c.days_to_expiration} DTE)")
        
        strikes = [leg.option.strike for leg in c.legs]
        print(f"Structure: {strikes[0]}/{strikes[1]}x2/{strikes[2]}")
        print(f"Max Profit: ${c.max_profit:.2f}")
        print(f"Max Loss: ${c.max_loss:.2f}")
        print(f"Return on Risk: {c.return_on_risk:.1%}")
        print(f"POP: {c.probability_of_profit:.1%}")
        print(f"Breakevens: ${c.breakeven_low:.2f} - ${c.breakeven_high:.2f}")
    
    # Example 5: Serialization
    print_separator()
    print("EXAMPLE 5: JSON Serialization")
    print("-" * 50)
    
    if candidates1:
        import json
        d = candidates1[0].to_dict()
        json_str = json.dumps(d, indent=2, default=str)
        print("\nCandidate as JSON (truncated):")
        print(json_str[:600] + "..." if len(json_str) > 600 else json_str)
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
