"""
Portfolio Risk Aggregation Engine Example

Demonstrates how the portfolio engine aggregates open position risk
into a PortfolioSnapshot compatible with the sizing engine.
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
from volaris.strategies.iron_condor.models import GreeksSnapshot
from volaris.portfolio import (
    OpenPosition,
    aggregate_portfolio,
    DEFAULT_PORTFOLIO_CONFIG,
)
from volaris.portfolio.engine import get_portfolio_summary
from volaris.portfolio.models import PositionStatus


def make_regime_state() -> RegimeState:
    return RegimeState(
        symbol="SPY",
        timestamp=datetime.now(),
        vol_regime=VolatilityRegime.HIGH_IV,
        trend_regime=TrendRegime.RANGE_BOUND,
        event_risk=EventRisk.NORMAL,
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
            event_reasoning="Mock NORMAL",
        ),
    )


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Portfolio Risk Aggregation Engine — Examples")
    print("=" * 70)
    
    # Example 1: Basic portfolio with multiple positions
    print_separator()
    print("EXAMPLE 1: Basic Portfolio Aggregation")
    print("          Multiple positions across strategies")
    print("-" * 50)
    
    positions1 = [
        OpenPosition(
            position_id="IC_SPY_001",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=3,
            entry_price=-1.50,
            per_contract_max_loss=500.0,
            expiration=date.today() + timedelta(days=35),
            greeks=GreeksSnapshot(delta=0.02, gamma=0.001, theta=0.08, vega=-0.05),
        ),
        OpenPosition(
            position_id="IC_SPY_002",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=2,
            entry_price=-1.25,
            per_contract_max_loss=450.0,
            expiration=date.today() + timedelta(days=28),
            greeks=GreeksSnapshot(delta=-0.05, gamma=0.002, theta=0.10, vega=-0.06),
        ),
        OpenPosition(
            position_id="BWB_QQQ_001",
            strategy_type="broken_wing_butterfly",
            underlying="QQQ",
            contracts=2,
            entry_price=-0.30,
            per_contract_max_loss=400.0,
            expiration=date.today() + timedelta(days=42),
            greeks=GreeksSnapshot(delta=-0.08, gamma=0.001, theta=0.05, vega=-0.03),
        ),
    ]
    
    result1 = aggregate_portfolio(100000.0, positions1)
    
    # Build diagnostics
    from volaris.portfolio.engine import _aggregate_greeks, _check_concentration, _get_top_contributors
    from volaris.portfolio.models import PortfolioDiagnostics
    
    agg_greeks = _aggregate_greeks(positions1, DEFAULT_PORTFOLIO_CONFIG)
    
    risk_by_underlying = {"SPY": 2400.0, "QQQ": 800.0}
    risk_by_strategy = {"iron_condor": 2400.0, "broken_wing_butterfly": 800.0}
    
    warnings = _check_concentration(risk_by_underlying, risk_by_strategy, 100000.0, None, DEFAULT_PORTFOLIO_CONFIG)
    top_contributors = _get_top_contributors(positions1, 3200.0, 3)
    
    diagnostics1 = PortfolioDiagnostics(
        total_positions=len(positions1),
        positions_with_max_loss=3,
        positions_missing_max_loss=0,
        top_risk_contributors=tuple(top_contributors),
        concentration_warnings=tuple(warnings),
        aggregated_greeks=agg_greeks,
        near_expiration_positions=0,
        calculation_notes=("Aggregated 3 positions", f"Total risk: $3200.00"),
    )
    
    print(get_portfolio_summary(result1, diagnostics1))
    
    # Example 2: Portfolio with concentration
    print_separator()
    print("EXAMPLE 2: Concentration Warning")
    print("          Single underlying exceeds threshold")
    print("-" * 50)
    
    positions2 = [
        OpenPosition(
            position_id="IC_SPY_001",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=5,
            entry_price=-2.00,
            per_contract_max_loss=600.0,
            expiration=date.today() + timedelta(days=30),
        ),
        OpenPosition(
            position_id="IC_SPY_002",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=4,
            entry_price=-1.75,
            per_contract_max_loss=550.0,
            expiration=date.today() + timedelta(days=25),
        ),
    ]
    
    result2 = aggregate_portfolio(100000.0, positions2)
    
    # 5*600 + 4*550 = 3000 + 2200 = 5200 = 5.2% in SPY (exceeds 3% limit)
    risk_by_underlying2 = {"SPY": 5200.0}
    risk_by_strategy2 = {"iron_condor": 5200.0}
    
    warnings2 = _check_concentration(risk_by_underlying2, risk_by_strategy2, 100000.0, None, DEFAULT_PORTFOLIO_CONFIG)
    
    print(f"\nTotal SPY Risk: ${5200:.2f} (5.2% of equity)")
    print(f"Max Underlying Limit: {DEFAULT_PORTFOLIO_CONFIG.concentration.max_underlying_risk_pct:.1%}")
    print(f"\nConcentration Warnings: {len(warnings2)}")
    for w in warnings2:
        print(f"  [!] {w.message}")
    
    # Example 3: Near expiration positions
    print_separator()
    print("EXAMPLE 3: Near Expiration Tracking")
    print("          Positions within 7 days of expiration")
    print("-" * 50)
    
    positions3 = [
        OpenPosition(
            position_id="IC_SPY_NEAR",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=2,
            entry_price=-1.00,
            per_contract_max_loss=400.0,
            expiration=date.today() + timedelta(days=5),  # Near expiration
        ),
        OpenPosition(
            position_id="IC_SPY_FAR",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=3,
            entry_price=-1.50,
            per_contract_max_loss=500.0,
            expiration=date.today() + timedelta(days=35),  # Not near
        ),
    ]
    
    result3 = aggregate_portfolio(100000.0, positions3)
    
    near_exp_count = sum(1 for p in positions3 if p.is_near_expiration)
    print(f"\nTotal Positions: {len(positions3)}")
    print(f"Near Expiration: {near_exp_count}")
    
    for p in positions3:
        status = "[!] NEAR EXPIRATION" if p.is_near_expiration else ""
        print(f"  {p.position_id}: {p.days_to_expiration} DTE {status}")
    
    # Example 4: Greek aggregation
    print_separator()
    print("EXAMPLE 4: Portfolio Greeks Aggregation")
    print("-" * 50)
    
    positions4 = [
        OpenPosition(
            position_id="IC_001",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=3,
            entry_price=-1.50,
            per_contract_max_loss=500.0,
            expiration=date.today() + timedelta(days=30),
            greeks=GreeksSnapshot(delta=0.05, gamma=0.002, theta=0.10, vega=-0.08),
        ),
        OpenPosition(
            position_id="CD_001",
            strategy_type="calendar_diagonal",
            underlying="QQQ",
            contracts=2,
            entry_price=2.50,
            per_contract_max_loss=250.0,
            expiration=date.today() + timedelta(days=45),
            greeks=GreeksSnapshot(delta=-0.10, gamma=0.001, theta=0.03, vega=0.15),
        ),
    ]
    
    agg_greeks4 = _aggregate_greeks(positions4, DEFAULT_PORTFOLIO_CONFIG)
    
    print(f"\nPositions with Greeks: {agg_greeks4.positions_with_greeks}")
    print(f"Coverage: {agg_greeks4.greeks_coverage_pct:.0%}")
    print(f"\nPortfolio Greeks:")
    print(f"  Net Delta: {agg_greeks4.net_delta:+.0f}")
    print(f"  Net Gamma: {agg_greeks4.net_gamma:+.2f}")
    print(f"  Net Theta: {agg_greeks4.net_theta:+.2f}/day")
    print(f"  Net Vega:  {agg_greeks4.net_vega:+.2f}")
    
    # Example 5: Integration with sizing
    print_separator()
    print("EXAMPLE 5: Integration with Sizing Engine")
    print("          Using aggregated portfolio for new trade sizing")
    print("-" * 50)
    
    regime = make_regime_state()
    permission = permission_from_regime(regime)
    
    # Aggregate existing positions
    existing_positions = [
        OpenPosition(
            position_id="IC_001",
            strategy_type="iron_condor",
            underlying="SPY",
            contracts=2,
            entry_price=-1.50,
            per_contract_max_loss=500.0,
            expiration=date.today() + timedelta(days=30),
        ),
    ]
    
    portfolio = aggregate_portfolio(100000.0, existing_positions, permission)
    
    print(f"\nCurrent Portfolio State:")
    print(f"  Equity: ${portfolio.account_equity:,.0f}")
    print(f"  Open Risk: ${portfolio.current_open_risk:.2f} ({portfolio.current_open_risk_pct:.2%})")
    print(f"  Positions: {portfolio.total_open_positions}")
    
    print(f"\nStrategy Buckets:")
    for bucket in portfolio.strategy_buckets.values():
        print(f"  {bucket.strategy_type}: ${bucket.current_risk:.2f} ({bucket.current_risk_pct:.2%})")
        print(f"    Positions: {bucket.open_positions}, Max: {bucket.max_alloc_pct:.1%}")
    
    # Show this can be passed to sizing engine
    print(f"\n-> This PortfolioSnapshot is ready to be passed to size_trade()")
    
    # Example 6: Serialization
    print_separator()
    print("EXAMPLE 6: JSON Serialization")
    print("-" * 50)
    
    import json
    
    position = positions1[0]
    pos_dict = position.to_dict()
    print("\nPosition as JSON:")
    print(json.dumps(pos_dict, indent=2, default=str))
    
    portfolio_dict = result1.to_dict()
    print("\nPortfolio Snapshot as JSON:")
    print(json.dumps(portfolio_dict, indent=2, default=str)[:600] + "...")
    
    print_separator()
    print("Examples complete.")


if __name__ == "__main__":
    main()
