"""
Trade Management Engine Example

Demonstrates how the management engine evaluates open positions
and recommends lifecycle actions based on profit, loss, and time rules.
"""

import sys
import os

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
from volaris.permissions import permission_from_regime
from volaris.management import (
    ManagementAction,
    Urgency,
    PositionMetrics,
    evaluate_position,
    evaluate_positions,
    DEFAULT_MANAGEMENT_CONFIG,
)


def make_regime_state(
    event_risk: EventRisk = EventRisk.NORMAL,
) -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=event_risk,
        risk_multipliers={"vol": 1.0, "trend": 1.0, "event": 1.0, "overall": 1.0},
        confidence=ConfidenceBreakdown(
            vol_confidence=0.8,
            trend_confidence=0.8,
            event_confidence=0.8,
            overall_confidence=0.8,
            weights_used={"vol": 0.4, "trend": 0.4, "event": 0.2},
        ),
        diagnostics=RegimeDiagnostics(
            inputs_summary={"source": "mock"},
            volatility_metrics={"iv_rank": 0.7},
            trend_metrics={"ma_slope": 0.0},
            event_metrics={"days_to_event": 15},
            volatility_reasoning="Mock HIGH_IV",
            trend_reasoning="Mock RANGE_BOUND",
            event_reasoning=f"Mock {event_risk.value}",
        ),
    )


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Trade Management Engine -- Examples")
    print("=" * 70)
    
    # Example 1: Position at profit target
    print_separator()
    print("EXAMPLE 1: Profit Target Reached")
    print("          Iron Condor at 60% of max profit")
    print("-" * 50)
    
    # Max profit = 1.50 * 2 contracts * 100 = $300
    # Unrealized PnL = $180 = 60% of max profit
    metrics1 = PositionMetrics(
        position_id="IC_SPY_001",
        strategy_type="iron_condor",
        underlying="SPY",
        entry_credit_or_debit=-1.50,
        entry_max_loss=500.0,
        entry_dte=45,
        contracts=2,
        current_mark=-0.60,
        current_dte=30,
        unrealized_pnl=180.0,
    )
    
    print(f"\nPosition: {metrics1.position_id}")
    print(f"Strategy: {metrics1.strategy_type}")
    print(f"Entry Credit: ${abs(metrics1.entry_credit_or_debit):.2f}/share")
    print(f"Max Profit: ${metrics1.max_profit:.2f}")
    print(f"Unrealized P&L: ${metrics1.unrealized_pnl:.2f}")
    print(f"Profit %: {metrics1.profit_pct:.1%}")
    
    decision1 = evaluate_position(metrics1)
    
    print(f"\n>>> ACTION: {decision1.action.value.upper()}")
    print(f">>> URGENCY: {decision1.urgency.value.upper()}")
    print(f"\nTriggered Rule: {decision1.triggered_rules[0]}")
    for note in decision1.notes:
        print(f"  - {note}")
    
    # Example 2: Position at loss limit
    print_separator()
    print("EXAMPLE 2: Loss Limit Breached")
    print("          Iron Condor at 80% of max loss")
    print("-" * 50)
    
    metrics2 = PositionMetrics(
        position_id="IC_SPY_002",
        strategy_type="iron_condor",
        underlying="SPY",
        entry_credit_or_debit=-1.50,
        entry_max_loss=500.0,
        entry_dte=45,
        contracts=2,
        current_mark=-2.50,
        current_dte=25,
        unrealized_pnl=-800.0,  # 80% of $1000 max loss
    )
    
    print(f"\nPosition: {metrics2.position_id}")
    print(f"Unrealized P&L: ${metrics2.unrealized_pnl:.2f}")
    print(f"Max Loss: ${metrics2.total_max_loss:.2f}")
    print(f"Loss %: {metrics2.loss_pct:.1%}")
    
    decision2 = evaluate_position(metrics2)
    
    print(f"\n>>> ACTION: {decision2.action.value.upper()}")
    print(f">>> URGENCY: {decision2.urgency.value.upper()}")
    for note in decision2.notes:
        print(f"  - {note}")
    
    # Example 3: Time-based exit (low DTE)
    print_separator()
    print("EXAMPLE 3: Time-Based Exit")
    print("          Iron Condor at 5 DTE")
    print("-" * 50)
    
    metrics3 = PositionMetrics(
        position_id="IC_SPY_003",
        strategy_type="iron_condor",
        underlying="SPY",
        entry_credit_or_debit=-1.50,
        entry_max_loss=500.0,
        entry_dte=45,
        contracts=2,
        current_mark=-0.80,
        current_dte=5,  # Below 7 DTE threshold
        unrealized_pnl=140.0,
    )
    
    regime3 = make_regime_state()
    permission3 = permission_from_regime(regime3)
    
    print(f"\nPosition: {metrics3.position_id}")
    print(f"DTE: {metrics3.current_dte} days")
    print(f"Min DTE Threshold: {DEFAULT_MANAGEMENT_CONFIG.dte_thresholds.credit_strategy_min_dte}")
    
    decision3 = evaluate_position(metrics3, regime3, permission3)
    
    print(f"\n>>> ACTION: {decision3.action.value.upper()}")
    print(f">>> URGENCY: {decision3.urgency.value.upper()}")
    for note in decision3.notes:
        print(f"  - {note}")
    
    # Example 4: Force exit on event risk
    print_separator()
    print("EXAMPLE 4: Force Exit on Event Risk")
    print("          Event risk escalates to AVOID_SHORT_PREMIUM")
    print("-" * 50)
    
    metrics4 = PositionMetrics(
        position_id="IC_SPY_004",
        strategy_type="iron_condor",
        underlying="SPY",
        entry_credit_or_debit=-1.50,
        entry_max_loss=500.0,
        entry_dte=45,
        contracts=2,
        current_mark=-0.90,
        current_dte=20,
        unrealized_pnl=120.0,  # Position is profitable
    )
    
    regime4 = make_regime_state(event_risk=EventRisk.AVOID_SHORT_PREMIUM)
    
    print(f"\nPosition: {metrics4.position_id}")
    print(f"Strategy: {metrics4.strategy_type} (short premium)")
    print(f"Event Risk: {regime4.event_risk.value}")
    print(f"Unrealized P&L: ${metrics4.unrealized_pnl:.2f} (profitable!)")
    
    decision4 = evaluate_position(metrics4, regime4)
    
    print(f"\n>>> ACTION: {decision4.action.value.upper()}")
    print(f">>> URGENCY: {decision4.urgency.value.upper()}")
    for note in decision4.notes:
        print(f"  - {note}")
    
    # Example 5: Healthy position - HOLD
    print_separator()
    print("EXAMPLE 5: Healthy Position")
    print("          Iron Condor at 30% profit, 30 DTE")
    print("-" * 50)
    
    metrics5 = PositionMetrics(
        position_id="IC_SPY_005",
        strategy_type="iron_condor",
        underlying="SPY",
        entry_credit_or_debit=-1.50,
        entry_max_loss=500.0,
        entry_dte=45,
        contracts=2,
        current_mark=-1.05,
        current_dte=30,
        unrealized_pnl=90.0,  # 30% profit
    )
    
    decision5 = evaluate_position(metrics5)
    
    print(f"\nPosition: {metrics5.position_id}")
    print(f"DTE: {metrics5.current_dte}")
    print(f"Profit: ${metrics5.unrealized_pnl:.2f} ({metrics5.profit_pct:.1%})")
    
    print(f"\n>>> ACTION: {decision5.action.value.upper()}")
    print(f">>> URGENCY: {decision5.urgency.value.upper()}")
    for note in decision5.notes:
        print(f"  - {note}")
    
    # Example 6: Multiple positions portfolio review
    print_separator()
    print("EXAMPLE 6: Portfolio Review")
    print("          Evaluating multiple positions")
    print("-" * 50)
    
    positions = [
        PositionMetrics(
            position_id="IC_SPY_A",
            strategy_type="iron_condor",
            underlying="SPY",
            entry_credit_or_debit=-1.50,
            entry_max_loss=500.0,
            entry_dte=45,
            contracts=2,
            current_mark=-0.60,
            current_dte=20,
            unrealized_pnl=180.0,  # Profit target
        ),
        PositionMetrics(
            position_id="BWB_QQQ_B",
            strategy_type="broken_wing_butterfly",
            underlying="QQQ",
            entry_credit_or_debit=-0.50,
            entry_max_loss=400.0,
            entry_dte=35,
            contracts=3,
            current_mark=-0.30,
            current_dte=5,  # Low DTE
            unrealized_pnl=60.0,
        ),
        PositionMetrics(
            position_id="DD_IWM_C",
            strategy_type="directional_debit_spread",
            underlying="IWM",
            entry_credit_or_debit=2.00,
            entry_max_loss=200.0,
            entry_dte=30,
            contracts=2,
            current_mark=2.50,
            current_dte=25,
            unrealized_pnl=100.0,
        ),
    ]
    
    regime6 = make_regime_state()
    permission6 = permission_from_regime(regime6)
    
    decisions = evaluate_positions(positions, regime6, permission6)
    
    print(f"\nEvaluated {len(decisions)} positions")
    print(f"Sorted by urgency (HIGH first)\n")
    
    for decision in decisions:
        action_str = decision.action.value.upper()
        urgency_str = decision.urgency.value.upper()
        print(f"[{urgency_str}] {decision.position_id}: {action_str}")
        print(f"        {decision.notes[0]}")
    
    # Example 7: JSON serialization
    print_separator()
    print("EXAMPLE 7: JSON Serialization")
    print("-" * 50)
    
    import json
    
    d = decision1.to_dict()
    print("\nDecision as JSON:")
    print(json.dumps(d, indent=2, default=str))
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
