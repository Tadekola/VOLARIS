"""
Scoring & Selection Engine Example

Demonstrates how the selection engine evaluates, scores, and ranks
trade candidates to produce top N recommendations.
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
from volaris.permissions import permission_from_regime
from volaris.strategies.iron_condor.models import (
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
)
from volaris.sizing.models import PortfolioSnapshot
from volaris.selection import (
    select_top_trades,
    DEFAULT_SELECTION_CONFIG,
)


def make_regime_state(
    vol_regime: VolatilityRegime = VolatilityRegime.HIGH_IV,
    trend_regime: TrendRegime = TrendRegime.RANGE_BOUND,
    event_risk: EventRisk = EventRisk.NORMAL,
    overall_confidence: float = 0.80,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=vol_regime,
        trend_regime=trend_regime,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 1.0},
        confidence=ConfidenceBreakdown(
            vol_confidence=overall_confidence,
            trend_confidence=overall_confidence,
            event_confidence=overall_confidence,
            overall_confidence=overall_confidence,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={"source": "mock"},
            volatility_metrics={"iv_rank": 0.7},
            trend_metrics={"ma_slope": 0.0},
            event_metrics={"days_to_event": 15},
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
    expiration_days: int = 45,
) -> StrategyCandidate:
    expiration = date.today() + timedelta(days=expiration_days)
    
    diagnostics = StrategyDiagnostics(
        construction_method=f"{strategy_type}_demo",
        short_put_selection="Demo",
        short_call_selection="Demo",
        wing_width_rationale="Demo",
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
) -> PortfolioSnapshot:
    return PortfolioSnapshot(
        account_equity=equity,
        current_open_risk=current_risk,
        strategy_buckets={},
    )


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Scoring & Selection Engine -- Examples")
    print("=" * 70)
    
    # Example 1: Basic Top N Selection
    print_separator()
    print("EXAMPLE 1: Basic Top N Selection")
    print("          HIGH_IV + RANGE_BOUND -- ideal for iron condors")
    print("-" * 50)
    
    regime1 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission1 = permission_from_regime(regime1)
    portfolio1 = make_portfolio(equity=100000.0, current_risk=0.0)
    
    candidates1 = {
        "iron_condor": [
            make_mock_candidate("iron_condor", max_loss=5.0, max_profit=2.0),
            make_mock_candidate("iron_condor", max_loss=4.0, max_profit=2.5),
            make_mock_candidate("iron_condor", max_loss=6.0, max_profit=3.0),
        ],
        "broken_wing_butterfly": [
            make_mock_candidate("broken_wing_butterfly", max_loss=4.0, max_profit=3.0),
        ],
    }
    
    print(f"\nRegime: {regime1.vol_regime.value} + {regime1.trend_regime.value}")
    print(f"Total Candidates: {sum(len(c) for c in candidates1.values())}")
    
    result1 = select_top_trades(candidates1, regime1, permission1, portfolio1)
    
    print(f"\nApproved Recommendations: {result1.approved_count}")
    print(f"Total Recommended Risk: ${result1.total_recommended_risk:,.2f}")
    
    for rec in result1.recommendations:
        print(f"\n--- Rank #{rec.rank}: {rec.strategy_type} ---")
        print(f"Score: {rec.total_score:.1f}/100")
        print(f"Contracts: {rec.contracts}")
        if rec.is_approved:
            print(f"Max Loss: ${rec.sizing_result.total_max_loss:.2f}")
        print(f"\nScore Breakdown:")
        print(f"  Regime Alignment: {rec.score_breakdown.regime_alignment:.1f}")
        print(f"  Risk Budget Fit: {rec.score_breakdown.risk_budget_fit:.1f}")
        print(f"  Return on Risk: {rec.score_breakdown.return_on_risk:.1f}")
    
    # Example 2: Regime-Aware Selection
    print_separator()
    print("EXAMPLE 2: Regime-Aware Selection")
    print("          LOW_IV -- calendars preferred over iron condors")
    print("-" * 50)
    
    regime2 = make_regime_state(
        vol_regime=VolatilityRegime.LOW_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
    )
    permission2 = permission_from_regime(regime2)
    
    candidates2 = {
        "iron_condor": [
            make_mock_candidate("iron_condor", max_loss=5.0, max_profit=2.0),
        ],
        "calendar_diagonal": [
            make_mock_candidate("calendar_diagonal", max_loss=3.0, max_profit=2.0),
        ],
    }
    
    print(f"\nRegime: {regime2.vol_regime.value} -- LOW_IV")
    
    result2 = select_top_trades(candidates2, regime2, permission2, portfolio1)
    
    print(f"\nRejections: {result2.rejected_summary}")
    print(f"Approved: {result2.approved_count}")
    
    for rec in result2.recommendations:
        print(f"\n{rec.strategy_type}: Score {rec.total_score:.1f}")
        print(f"  Regime Alignment: {rec.score_breakdown.regime_alignment:.1f}")
    
    # Example 3: Event Risk Penalties
    print_separator()
    print("EXAMPLE 3: Event Risk Penalties")
    print("          ELEVATED event risk reduces scores")
    print("-" * 50)
    
    regime3 = make_regime_state(
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.ELEVATED,
    )
    permission3 = permission_from_regime(regime3)
    
    candidates3 = {
        "iron_condor": [
            make_mock_candidate("iron_condor", max_loss=5.0, max_profit=2.0),
        ],
    }
    
    result3 = select_top_trades(candidates3, regime3, permission3, portfolio1)
    
    print(f"\nEvent Risk: {regime3.event_risk.value}")
    
    if result3.recommendations:
        rec = result3.recommendations[0]
        print(f"\nScore: {rec.total_score:.1f}")
        print(f"Event Risk Penalty: {rec.score_breakdown.event_risk_penalty:.1f}")
        if rec.warnings:
            print(f"Warnings: {list(rec.warnings)}")
    
    # Example 4: Portfolio with Existing Risk
    print_separator()
    print("EXAMPLE 4: Portfolio Capacity Constraints")
    print("          Existing positions limit new recommendations")
    print("-" * 50)
    
    portfolio4 = make_portfolio(equity=100000.0, current_risk=5000.0)  # 5% already used
    
    print(f"\nPortfolio Equity: ${portfolio4.account_equity:,.0f}")
    print(f"Current Risk: ${portfolio4.current_open_risk:,.0f} ({portfolio4.current_open_risk_pct:.1%})")
    print(f"Max Risk (7%): ${portfolio4.account_equity * 0.07:,.0f}")
    print(f"Remaining Capacity: ${portfolio4.account_equity * 0.07 - portfolio4.current_open_risk:,.0f}")
    
    result4 = select_top_trades(candidates1, regime1, permission1, portfolio4)
    
    print(f"\nRecommendations: {result4.approved_count}")
    print(f"Portfolio Risk After: ${result4.portfolio_risk_after:,.2f}")
    print(f"Capacity Remaining: ${result4.portfolio_capacity_remaining:,.2f}")
    
    # Example 5: Multiple Strategies Ranked
    print_separator()
    print("EXAMPLE 5: Cross-Strategy Ranking")
    print("          Multiple strategy types ranked together")
    print("-" * 50)
    
    regime5 = make_regime_state(
        vol_regime=VolatilityRegime.NORMAL_IV,
        trend_regime=TrendRegime.TRENDING_UP,
        event_risk=EventRisk.NORMAL,
    )
    permission5 = permission_from_regime(regime5)
    
    candidates5 = {
        "iron_condor": [
            make_mock_candidate("iron_condor", max_loss=5.0, max_profit=2.0),
        ],
        "broken_wing_butterfly": [
            make_mock_candidate("broken_wing_butterfly", max_loss=4.0, max_profit=3.0),
        ],
        "directional_debit_spread": [
            make_mock_candidate("directional_debit_spread", max_loss=3.0, max_profit=6.0),
        ],
    }
    
    print(f"\nRegime: NORMAL_IV + TRENDING_UP")
    
    result5 = select_top_trades(candidates5, regime5, permission5, portfolio1)
    
    print(f"\nRanked Recommendations:")
    for rec in result5.recommendations:
        print(f"  #{rec.rank} {rec.strategy_type}: {rec.total_score:.1f} (Regime: {rec.score_breakdown.regime_alignment:.0f})")
    
    # Example 6: Full Summary Output
    print_separator()
    print("EXAMPLE 6: Full Summary Output")
    print("-" * 50)
    
    print(result1.summary()[:1500])
    
    # Example 7: JSON Serialization
    print_separator()
    print("EXAMPLE 7: JSON Serialization")
    print("-" * 50)
    
    import json
    
    if result1.recommendations:
        d = result1.recommendations[0].to_dict()
        print("\nTop Recommendation as JSON:")
        print(json.dumps(d, indent=2, default=str)[:600] + "...")
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
