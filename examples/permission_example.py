"""
Permission Engine Example

Demonstrates how the Strategy Permissioning Engine translates
RegimeState into enforceable PermissionState.
"""

import sys
import os

# Ensure project root is in path for imports
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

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
    permission_from_regime,
    get_allowed_strategies,
    StrategyType,
)


def make_mock_regime(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
    overall_confidence: float = 0.8,
    symbol: str = "SPY",
) -> RegimeState:
    """Create a mock RegimeState for demonstration."""
    return RegimeState(
        symbol=symbol,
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
            volatility_metrics={"iv_rank": 0.5, "iv_percentile": 0.5},
            trend_metrics={"ma_slope": 0.0, "atr_ratio": 1.0},
            event_metrics={"days_to_event": 10},
            volatility_reasoning=f"Mock {vol_regime.value} regime",
            trend_reasoning=f"Mock {trend_regime.value} regime",
            event_reasoning=f"Mock {event_risk.value} event risk",
        ),
    )


def print_separator():
    """Print a visual separator."""
    print("\n" + "=" * 70 + "\n")


def main():
    """Run permission engine examples."""
    
    print("=" * 70)
    print("VOLARIS Strategy Permissioning Engine — Examples")
    print("=" * 70)
    
    # =========================================================================
    # Example 1: Ideal conditions for Iron Condors
    # =========================================================================
    print_separator()
    print("EXAMPLE 1: HIGH_IV + RANGE_BOUND + NORMAL")
    print("         (Ideal for short premium strategies)")
    print("-" * 50)
    
    regime1 = make_mock_regime(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    
    permission1 = permission_from_regime(regime1)
    print(permission1.summary())
    
    # =========================================================================
    # Example 2: Low IV favors long premium
    # =========================================================================
    print_separator()
    print("EXAMPLE 2: LOW_IV + RANGE_BOUND + NORMAL")
    print("         (Premium too cheap — favor long premium)")
    print("-" * 50)
    
    regime2 = make_mock_regime(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    
    permission2 = permission_from_regime(regime2)
    print(permission2.summary())
    
    # =========================================================================
    # Example 3: Event risk blocks short premium
    # =========================================================================
    print_separator()
    print("EXAMPLE 3: HIGH_IV + RANGE_BOUND + AVOID_SHORT_PREMIUM")
    print("         (Event imminent — no short premium despite HIGH_IV)")
    print("-" * 50)
    
    regime3 = make_mock_regime(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.AVOID_SHORT_PREMIUM,
    )
    
    permission3 = permission_from_regime(regime3)
    print(permission3.summary())
    
    # =========================================================================
    # Example 4: Trending market
    # =========================================================================
    print_separator()
    print("EXAMPLE 4: NORMAL_IV + TRENDING_UP + NORMAL")
    print("         (Trend caps neutral strategies, favors directional)")
    print("-" * 50)
    
    regime4 = make_mock_regime(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    
    permission4 = permission_from_regime(regime4)
    print(permission4.summary())
    
    # =========================================================================
    # Example 5: Low confidence applies gate
    # =========================================================================
    print_separator()
    print("EXAMPLE 5: NORMAL_IV + RANGE_BOUND + NORMAL (LOW CONFIDENCE)")
    print("         (Confidence gate reduces all allocations)")
    print("-" * 50)
    
    regime5 = make_mock_regime(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
        overall_confidence=0.4,  # Below threshold
    )
    
    permission5 = permission_from_regime(regime5)
    print(permission5.summary())
    
    # =========================================================================
    # Example 6: Stressed IV — defensive posture
    # =========================================================================
    print_separator()
    print("EXAMPLE 6: STRESSED_IV + TRENDING_DOWN + ELEVATED")
    print("         (Crisis conditions — minimal activity)")
    print("-" * 50)
    
    regime6 = make_mock_regime(
        vol_regime=VolatilityRegime.STRESSED_IV,
        trend_regime=TrendRegime.TRENDING_DOWN,
        event_risk=EventRisk.ELEVATED,
    )
    
    permission6 = permission_from_regime(regime6)
    print(permission6.summary())
    
    # =========================================================================
    # Quick lookup examples
    # =========================================================================
    print_separator()
    print("QUICK LOOKUP EXAMPLES")
    print("-" * 50)
    
    # Example: What strategies are allowed in current regime?
    print("\nAllowed strategies in HIGH_IV + RANGE_BOUND + NORMAL:")
    allowed = get_allowed_strategies(regime1)
    for strategy in allowed:
        print(f"  ✓ {strategy.value}")
    
    print("\nAllowed strategies in LOW_IV + RANGE_BOUND + NORMAL:")
    allowed = get_allowed_strategies(regime2)
    for strategy in allowed:
        print(f"  ✓ {strategy.value}")
    
    print("\nBlocked strategies in LOW_IV + RANGE_BOUND + NORMAL:")
    blocked = permission2.blocked_strategies
    for strategy in blocked:
        print(f"  ✗ {strategy.value}")
    
    # =========================================================================
    # Serialization example
    # =========================================================================
    print_separator()
    print("SERIALIZATION EXAMPLE")
    print("-" * 50)
    
    import json
    
    # Convert to dict for storage/logging
    perm_dict = permission1.to_dict()
    print("\nPermissionState as JSON (first 500 chars):")
    json_str = json.dumps(perm_dict, indent=2)
    print(json_str[:500] + "..." if len(json_str) > 500 else json_str)
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
