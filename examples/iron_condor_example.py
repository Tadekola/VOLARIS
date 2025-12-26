"""
Iron Condor Strategy Engine Example

Demonstrates how the Iron Condor engine generates candidates
based on PermissionState and option chain data.
"""

import sys
import os

# Ensure project root is in path for imports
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
from volaris.permissions import permission_from_regime
from volaris.strategies.iron_condor import (
    OptionType,
    GreeksSnapshot,
    UnderlyingSnapshot,
    OptionQuote,
    OptionChainSnapshot,
    generate_iron_condor_candidates,
    DEFAULT_IC_CONFIG,
)


def make_regime_state(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
    overall_confidence: float = 0.8,
) -> RegimeState:
    """Create a mock RegimeState for demonstration."""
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
            volatility_metrics={"iv_rank": 0.6, "iv_percentile": 0.65},
            trend_metrics={"ma_slope": 0.0, "atr_ratio": 1.0},
            event_metrics={"days_to_event": 15},
            volatility_reasoning=f"Mock {vol_regime.value} regime",
            trend_reasoning=f"Mock {trend_regime.value} regime",
            event_reasoning=f"Mock {event_risk.value} event risk",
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
    iv: float = 0.20,
) -> OptionQuote:
    """Create an option quote with greeks."""
    return OptionQuote(
        symbol=f"{underlying}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike)}",
        underlying=underlying,
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        implied_volatility=iv,
        volume=1000,
        open_interest=5000,
        greeks=GreeksSnapshot(
            delta=delta,
            gamma=0.02 * (1 - abs(delta)),
            theta=-0.05 * (bid + ask) / 2,
            vega=0.10 * (1 - abs(abs(delta) - 0.5) * 2),
        ),
    )


def generate_realistic_chain(
    symbol: str = "SPY",
    spot: float = 450.0,
    iv_level: float = 0.20,
    dte_list: list[int] = None,
) -> OptionChainSnapshot:
    """
    Generate a realistic option chain for demonstration.
    
    Creates puts and calls at standard strike intervals with
    appropriate pricing based on moneyness and IV.
    """
    if dte_list is None:
        dte_list = [30, 45, 60]
    
    underlying = UnderlyingSnapshot(
        symbol=symbol,
        price=spot,
        timestamp=datetime.now(),
        iv_rank=0.5 if iv_level < 0.25 else 0.7,
        iv_percentile=0.5 if iv_level < 0.25 else 0.7,
        historical_volatility=iv_level * 0.8,
    )
    
    quotes = []
    
    for dte in dte_list:
        expiration = date.today() + timedelta(days=dte)
        time_factor = (dte / 365) ** 0.5
        
        # Generate strikes: $5 increments from -15% to +15%
        strikes = [round(spot * (1 + pct), 0) for pct in 
                   [i * 0.01 for i in range(-15, 16)]]
        # Ensure $5 increment alignment
        strikes = sorted(set(round(s / 5) * 5 for s in strikes))
        
        for strike in strikes:
            moneyness = (spot - strike) / spot
            
            # Delta estimation (simplified Black-Scholes approximation)
            # Call delta decreases as strike increases above spot
            # Put delta is call_delta - 1
            from math import exp, log, sqrt
            try:
                d1 = (log(spot / strike) + 0.5 * iv_level ** 2 * dte / 365) / (iv_level * sqrt(dte / 365))
                # Approximate normal CDF
                call_delta = 0.5 * (1 + (2 / sqrt(3.14159)) * (d1 / sqrt(1 + d1 ** 2)))
                call_delta = max(0.01, min(0.99, call_delta))
            except:
                call_delta = 0.5 + moneyness * 5
                call_delta = max(0.01, min(0.99, call_delta))
            
            put_delta = call_delta - 1
            
            # Price estimation based on delta and IV
            # ATM options have highest extrinsic value
            atm_premium = spot * iv_level * time_factor * 0.4  # Rough ATM straddle / 2
            
            # OTM options cheaper, ITM have intrinsic
            if strike < spot:
                # Put is OTM, Call is ITM
                put_premium = atm_premium * abs(put_delta) * 2
                call_intrinsic = max(0, spot - strike)
                call_premium = call_intrinsic + atm_premium * (1 - call_delta) * 2
            else:
                # Call is OTM, Put is ITM
                call_premium = atm_premium * call_delta * 2
                put_intrinsic = max(0, strike - spot)
                put_premium = put_intrinsic + atm_premium * abs(put_delta) * 2
            
            # Ensure minimum premium
            put_premium = max(0.05, put_premium)
            call_premium = max(0.05, call_premium)
            
            # Add realistic spread (tighter for ATM, wider for OTM)
            spread_factor = 0.02 + 0.03 * abs(moneyness)
            
            # Put quote
            quotes.append(make_option_quote(
                underlying=symbol,
                expiration=expiration,
                strike=strike,
                option_type=OptionType.PUT,
                bid=put_premium * (1 - spread_factor),
                ask=put_premium * (1 + spread_factor),
                delta=put_delta,
                iv=iv_level * (1 + moneyness * 0.5),  # Volatility smile
            ))
            
            # Call quote
            quotes.append(make_option_quote(
                underlying=symbol,
                expiration=expiration,
                strike=strike,
                option_type=OptionType.CALL,
                bid=call_premium * (1 - spread_factor),
                ask=call_premium * (1 + spread_factor),
                delta=call_delta,
                iv=iv_level * (1 - moneyness * 0.3),  # Volatility smile
            ))
    
    return OptionChainSnapshot(
        underlying=underlying,
        quotes=quotes,
    )


def print_separator():
    """Print a visual separator."""
    print("\n" + "=" * 70 + "\n")


def main():
    """Run Iron Condor engine examples."""
    
    print("=" * 70)
    print("VOLARIS Iron Condor Strategy Engine — Examples")
    print("=" * 70)
    
    # =========================================================================
    # Example 1: Ideal conditions - HIGH_IV + RANGE_BOUND
    # =========================================================================
    print_separator()
    print("EXAMPLE 1: Ideal Conditions for Iron Condors")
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
    print(f"IV Level: 25% (HIGH_IV regime)")
    print(f"Available expirations: {[str(e) for e in chain1.expirations]}")
    from volaris.permissions import StrategyType
    print(f"\nPermission: IC {'ALLOWED' if permission1.is_allowed(StrategyType.IRON_CONDOR) else 'BLOCKED'}")
    
    candidates1 = generate_iron_condor_candidates(permission1, chain1)
    
    print(f"\nGenerated {len(candidates1)} candidate(s)")
    
    if candidates1:
        print("\n" + candidates1[0].summary())
    
    # =========================================================================
    # Example 2: LOW_IV blocks Iron Condors
    # =========================================================================
    print_separator()
    print("EXAMPLE 2: Low IV Blocks Iron Condors")
    print("          LOW_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission2 = permission_from_regime(regime2)
    chain2 = generate_realistic_chain(spot=450.0, iv_level=0.12)
    
    print(f"\nUnderlying: SPY @ ${chain2.underlying.price:.2f}")
    print(f"IV Level: 12% (LOW_IV regime)")
    
    from volaris.permissions import StrategyType
    print(f"IC Allowed: {permission2.is_allowed(StrategyType.IRON_CONDOR)}")
    
    candidates2 = generate_iron_condor_candidates(permission2, chain2)
    
    print(f"\nGenerated {len(candidates2)} candidate(s)")
    print("Result: No candidates — premium too cheap for short premium strategies")
    
    # =========================================================================
    # Example 3: Event Risk blocks short premium
    # =========================================================================
    print_separator()
    print("EXAMPLE 3: Event Risk Blocks Iron Condors")
    print("          HIGH_IV + RANGE_BOUND + AVOID_SHORT_PREMIUM")
    print("-" * 50)
    
    regime3 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.AVOID_SHORT_PREMIUM,
    )
    permission3 = permission_from_regime(regime3)
    chain3 = generate_realistic_chain(spot=450.0, iv_level=0.30)
    
    print(f"\nUnderlying: SPY @ ${chain3.underlying.price:.2f}")
    print(f"IV Level: 30% (HIGH_IV, but event imminent)")
    print(f"IC Allowed: {permission3.is_allowed(StrategyType.IRON_CONDOR)}")
    print(f"Event Risk: {regime3.event_risk.value}")
    
    candidates3 = generate_iron_condor_candidates(permission3, chain3)
    
    print(f"\nGenerated {len(candidates3)} candidate(s)")
    print("Result: No candidates — event risk blocks short premium despite high IV")
    
    # =========================================================================
    # Example 4: Multiple candidates with details
    # =========================================================================
    print_separator()
    print("EXAMPLE 4: Detailed Candidate Analysis")
    print("          NORMAL_IV + RANGE_BOUND + NORMAL")
    print("-" * 50)
    
    regime4 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission4 = permission_from_regime(regime4)
    chain4 = generate_realistic_chain(spot=450.0, iv_level=0.18, dte_list=[35, 45, 55])
    
    candidates4 = generate_iron_condor_candidates(permission4, chain4)
    
    print(f"\nGenerated {len(candidates4)} candidate(s)")
    
    for i, candidate in enumerate(candidates4):
        print(f"\n--- Candidate {i+1} ---")
        print(f"Expiration: {candidate.expiration} ({candidate.days_to_expiration} DTE)")
        print(f"Structure: {candidate.long_put_strike}/{candidate.short_put_strike}p - "
              f"{candidate.short_call_strike}/{candidate.long_call_strike}c")
        print(f"Credit: ${candidate.max_profit:.2f}")
        print(f"Max Loss: ${candidate.max_loss:.2f}")
        print(f"Return on Risk: {candidate.return_on_risk:.1%}")
        print(f"POP: {candidate.probability_of_profit:.1%}")
        print(f"Breakevens: ${candidate.breakeven_low:.2f} - ${candidate.breakeven_high:.2f}")
    
    # =========================================================================
    # Example 5: Serialization for storage/API
    # =========================================================================
    print_separator()
    print("EXAMPLE 5: JSON Serialization")
    print("-" * 50)
    
    if candidates1:
        import json
        
        candidate_dict = candidates1[0].to_dict()
        json_str = json.dumps(candidate_dict, indent=2, default=str)
        
        print("\nCandidate as JSON (truncated):")
        print(json_str[:800] + "..." if len(json_str) > 800 else json_str)
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
