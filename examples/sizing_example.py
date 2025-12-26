"""
Position Sizing Engine Example

Demonstrates how the sizing engine determines contract quantities
based on portfolio state, risk limits, and regime conditions.
"""

import sys
import os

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
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
)
from volaris.sizing import (
    PortfolioSnapshot,
    StrategyBucketRisk,
    SizedTradeIntent,
    SizingRejection,
    DEFAULT_SIZING_CONFIG,
    size_trade,
)


def make_regime_state(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
    overall_confidence: float = 0.80,
    risk_multiplier: float = 1.0,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": risk_multiplier},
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
            event_metrics={"days_to_event": 20},
            volatility_reasoning=f"Mock {vol_regime.value}",
            trend_reasoning=f"Mock {trend_regime.value}",
            event_reasoning=f"Mock {event_risk.value}",
        ),
    )


def make_mock_candidate(
    strategy_type: str = "iron_condor",
    max_loss: float = 5.0,
    max_profit: float = 2.0,
    underlying: str = "SPY",
) -> StrategyCandidate:
    expiration = date.today() + timedelta(days=45)
    
    diagnostics = StrategyDiagnostics(
        construction_method=f"{strategy_type}_demo",
        short_put_selection="Demo short put",
        short_call_selection="Demo short call",
        wing_width_rationale="Demo wing width",
        regime_adjustments=(),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type=strategy_type,
        underlying=underlying,
        expiration=expiration,
        legs=(),
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=440,
        breakeven_high=460,
        probability_of_profit=0.65,
        greeks=GreeksSnapshot(delta=0.0, gamma=0.0, theta=0.05, vega=-0.02),
        diagnostics=diagnostics,
    )


def make_portfolio(
    equity: float = 100000.0,
    current_risk: float = 0.0,
    strategy_buckets: dict = None,
) -> PortfolioSnapshot:
    if strategy_buckets is None:
        strategy_buckets = {}
    
    return PortfolioSnapshot(
        account_equity=equity,
        current_open_risk=current_risk,
        strategy_buckets=strategy_buckets,
    )


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Position Sizing Engine — Examples")
    print("=" * 70)
    
    # Example 1: Basic sizing
    print_separator()
    print("EXAMPLE 1: Basic Trade Sizing")
    print("          $100,000 equity, no open positions")
    print("-" * 50)
    
    regime1 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission1 = permission_from_regime(regime1)
    candidate1 = make_mock_candidate(max_loss=5.0, max_profit=2.0)
    portfolio1 = make_portfolio(equity=100000.0)
    
    print(f"\nPortfolio Equity: ${portfolio1.account_equity:,.0f}")
    print(f"Current Open Risk: ${portfolio1.current_open_risk:,.0f}")
    print(f"Candidate Max Loss: ${candidate1.max_loss:.2f}/share (${candidate1.max_loss * 100:.0f}/contract)")
    
    result1 = size_trade(candidate1, permission1, regime1, portfolio1)
    
    if isinstance(result1, SizedTradeIntent):
        print(f"\n{result1.summary()}")
        print(f"\nDiagnostics:")
        print(f"  Base Risk %: {result1.diagnostics.base_risk_pct:.2%}")
        print(f"  Adjusted Risk %: {result1.diagnostics.adjusted_risk_pct:.2%}")
        print(f"  Allowed Risk $: ${result1.diagnostics.allowed_risk_dollars:.2f}")
        print(f"  Raw Contracts: {result1.diagnostics.raw_contracts:.2f}")
    else:
        print(f"\nREJECTED: {result1.reason.value}")
        print(f"Details: {result1.reason_details}")
    
    # Example 2: Low confidence reduces sizing
    print_separator()
    print("EXAMPLE 2: Low Confidence Reduces Sizing")
    print("          Same candidate, 60% confidence")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
        overall_confidence=0.60,
    )
    permission2 = permission_from_regime(regime2)
    
    result2 = size_trade(candidate1, permission2, regime2, portfolio1)
    
    print(f"\nConfidence: {regime2.confidence.overall_confidence:.0%}")
    
    if isinstance(result2, SizedTradeIntent):
        print(f"Contracts: {result2.contracts} (vs {result1.contracts if isinstance(result1, SizedTradeIntent) else 'N/A'} at high confidence)")
        print(f"Total Risk: ${result2.total_max_loss:.2f}")
        print(f"Confidence Reduction Applied: {result2.diagnostics.confidence_reduction_applied}")
        if result2.diagnostics.warnings:
            print(f"Warnings: {result2.diagnostics.warnings}")
    else:
        print(f"\nREJECTED: {result2.reason.value}")
    
    # Example 3: Portfolio cap limits sizing
    print_separator()
    print("EXAMPLE 3: Portfolio Cap Limits Sizing")
    print("          Portfolio already at 6% risk (max is 7%)")
    print("-" * 50)
    
    portfolio3 = make_portfolio(equity=100000.0, current_risk=6000.0)
    
    print(f"\nCurrent Open Risk: ${portfolio3.current_open_risk:,.0f} ({portfolio3.current_open_risk_pct:.1%})")
    print(f"Remaining Capacity: ${100000 * 0.07 - 6000:.0f}")
    
    result3 = size_trade(candidate1, permission1, regime1, portfolio3)
    
    if isinstance(result3, SizedTradeIntent):
        print(f"\nContracts: {result3.contracts}")
        print(f"Portfolio Cap Binding: {result3.diagnostics.portfolio_cap_binding}")
    else:
        print(f"\nREJECTED: {result3.reason.value}")
    
    # Example 4: Strategy bucket limits
    print_separator()
    print("EXAMPLE 4: Strategy Bucket Capacity")
    print("          Iron condor bucket near capacity")
    print("-" * 50)
    
    bucket = StrategyBucketRisk(
        strategy_type="iron_condor",
        current_risk=2500.0,
        current_risk_pct=0.025,
        open_positions=2,
        max_alloc_pct=0.03,
    )
    portfolio4 = make_portfolio(
        equity=100000.0,
        current_risk=2500.0,
        strategy_buckets={"iron_condor": bucket},
    )
    
    print(f"\nBucket Current: ${bucket.current_risk:.0f} ({bucket.current_risk_pct:.1%})")
    print(f"Bucket Max: ${100000 * bucket.max_alloc_pct:.0f} ({bucket.max_alloc_pct:.1%})")
    print(f"Bucket Remaining: ${100000 * bucket.max_alloc_pct - bucket.current_risk:.0f}")
    
    result4 = size_trade(candidate1, permission1, regime1, portfolio4)
    
    if isinstance(result4, SizedTradeIntent):
        print(f"\nContracts: {result4.contracts}")
        print(f"Bucket Cap Binding: {result4.diagnostics.bucket_cap_binding}")
    else:
        print(f"\nREJECTED: {result4.reason.value}")
    
    # Example 5: Strategy not allowed
    print_separator()
    print("EXAMPLE 5: Strategy Not Allowed")
    print("          LOW_IV blocks iron condors")
    print("-" * 50)
    
    regime5 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission5 = permission_from_regime(regime5)
    
    print(f"\nIron Condor Allowed: {permission5.is_allowed(StrategyType.IRON_CONDOR)}")
    
    result5 = size_trade(candidate1, permission5, regime5, portfolio1)
    
    if isinstance(result5, SizingRejection):
        print(f"\n{result5.summary()}")
    
    # Example 6: Multiple strategies
    print_separator()
    print("EXAMPLE 6: Sizing Different Strategies")
    print("-" * 50)
    
    strategies = [
        ("iron_condor", 5.0, 2.0),
        ("broken_wing_butterfly", 4.0, 3.0),
        ("directional_debit_spread", 3.0, 7.0),
    ]
    
    regime6 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission6 = permission_from_regime(regime6)
    
    for strat_type, max_loss, max_profit in strategies:
        candidate = make_mock_candidate(strategy_type=strat_type, max_loss=max_loss, max_profit=max_profit)
        result = size_trade(candidate, permission6, regime6, portfolio1)
        
        allowed = permission6.is_allowed(StrategyType[strat_type.upper()])
        print(f"\n{strat_type.upper()}:")
        print(f"  Allowed: {allowed}")
        
        if isinstance(result, SizedTradeIntent):
            print(f"  Contracts: {result.contracts}")
            print(f"  Total Risk: ${result.total_max_loss:.2f} ({result.percent_of_equity:.2%})")
        else:
            print(f"  REJECTED: {result.reason.value}")
    
    # Example 7: Serialization
    print_separator()
    print("EXAMPLE 7: JSON Serialization")
    print("-" * 50)
    
    if isinstance(result1, SizedTradeIntent):
        import json
        d = result1.to_dict()
        json_str = json.dumps(d, indent=2, default=str)
        print("\nSized Trade as JSON:")
        print(json_str[:800] + "..." if len(json_str) > 800 else json_str)
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
