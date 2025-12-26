"""
Portfolio Risk Aggregation Engine

Main entry point for aggregating open position risk into a PortfolioSnapshot.
"""

import sys
import os
from datetime import datetime
from typing import Optional

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from volaris.sizing.models import PortfolioSnapshot, StrategyBucketRisk
from volaris.permissions import PermissionState, StrategyType

from .models import (
    OpenPosition,
    AggregatedGreeks,
    PortfolioDiagnostics,
    ConcentrationWarning,
    RiskContributor,
)
from .config import PortfolioConfig, DEFAULT_PORTFOLIO_CONFIG


def _get_strategy_type_enum(strategy_type_str: str) -> Optional[StrategyType]:
    """Convert strategy type string to enum."""
    mapping = {
        "iron_condor": StrategyType.IRON_CONDOR,
        "broken_wing_butterfly": StrategyType.BROKEN_WING_BUTTERFLY,
        "calendar_diagonal": StrategyType.CALENDAR_DIAGONAL,
        "directional_debit_spread": StrategyType.DIRECTIONAL_DEBIT_SPREAD,
    }
    return mapping.get(strategy_type_str)


def _calculate_position_risk(position: OpenPosition) -> float:
    """Calculate risk for a single position."""
    return position.per_contract_max_loss * position.contracts


def _aggregate_greeks(
    positions: list[OpenPosition],
    config: PortfolioConfig,
) -> Optional[AggregatedGreeks]:
    """Aggregate Greeks across all positions."""
    if not config.aggregation.aggregate_greeks:
        return None
    
    net_delta = 0.0
    net_gamma = 0.0
    net_theta = 0.0
    net_vega = 0.0
    with_greeks = 0
    missing_greeks = 0
    
    multiplier = config.aggregation.contract_multiplier
    
    for pos in positions:
        if pos.greeks is not None:
            # Scale by contracts and multiplier for dollar-denominated greeks
            net_delta += pos.greeks.delta * pos.contracts * multiplier
            net_gamma += pos.greeks.gamma * pos.contracts * multiplier
            net_theta += pos.greeks.theta * pos.contracts * multiplier
            net_vega += pos.greeks.vega * pos.contracts * multiplier
            with_greeks += 1
        else:
            missing_greeks += 1
    
    return AggregatedGreeks(
        net_delta=net_delta,
        net_gamma=net_gamma,
        net_theta=net_theta,
        net_vega=net_vega,
        positions_with_greeks=with_greeks,
        positions_missing_greeks=missing_greeks,
    )


def _check_concentration(
    risk_by_underlying: dict[str, float],
    risk_by_strategy: dict[str, float],
    equity: float,
    permission_state: Optional[PermissionState],
    config: PortfolioConfig,
) -> list[ConcentrationWarning]:
    """Check for concentration warnings."""
    warnings = []
    
    # Check underlying concentration
    for underlying, risk in risk_by_underlying.items():
        risk_pct = risk / equity if equity > 0 else 0
        
        if risk_pct > config.concentration.max_underlying_risk_pct:
            warnings.append(ConcentrationWarning(
                warning_type="underlying_concentration_exceeded",
                entity=underlying,
                current_value=risk_pct,
                limit_value=config.concentration.max_underlying_risk_pct,
                message=(
                    f"Underlying {underlying} at {risk_pct:.1%} exceeds "
                    f"max {config.concentration.max_underlying_risk_pct:.1%}"
                ),
            ))
        elif risk_pct > config.concentration.underlying_warning_pct:
            warnings.append(ConcentrationWarning(
                warning_type="underlying_concentration_warning",
                entity=underlying,
                current_value=risk_pct,
                limit_value=config.concentration.max_underlying_risk_pct,
                message=(
                    f"Underlying {underlying} at {risk_pct:.1%} approaching "
                    f"max {config.concentration.max_underlying_risk_pct:.1%}"
                ),
            ))
    
    # Check strategy concentration
    for strategy, risk in risk_by_strategy.items():
        risk_pct = risk / equity if equity > 0 else 0
        
        # Get limit from permission state if available
        strategy_enum = _get_strategy_type_enum(strategy)
        if permission_state and strategy_enum:
            constraints = permission_state.get_constraints(strategy_enum)
            if constraints:
                limit_pct = constraints.max_alloc_pct
            else:
                limit_pct = config.concentration.max_strategy_risk_pct
        else:
            limit_pct = config.concentration.max_strategy_risk_pct
        
        if risk_pct > limit_pct:
            warnings.append(ConcentrationWarning(
                warning_type="strategy_bucket_exceeded",
                entity=strategy,
                current_value=risk_pct,
                limit_value=limit_pct,
                message=(
                    f"Strategy {strategy} at {risk_pct:.1%} exceeds "
                    f"max {limit_pct:.1%}"
                ),
            ))
        elif risk_pct > limit_pct * 0.8:  # 80% of limit
            warnings.append(ConcentrationWarning(
                warning_type="strategy_bucket_warning",
                entity=strategy,
                current_value=risk_pct,
                limit_value=limit_pct,
                message=(
                    f"Strategy {strategy} at {risk_pct:.1%} approaching "
                    f"max {limit_pct:.1%}"
                ),
            ))
    
    return warnings


def _get_top_contributors(
    positions: list[OpenPosition],
    total_risk: float,
    count: int,
) -> list[RiskContributor]:
    """Get top risk contributors."""
    contributors = []
    
    for pos in positions:
        risk = _calculate_position_risk(pos)
        risk_pct = risk / total_risk if total_risk > 0 else 0
        contributors.append(RiskContributor(
            position_id=pos.position_id,
            strategy_type=pos.strategy_type,
            underlying=pos.underlying,
            risk_dollars=risk,
            risk_pct=risk_pct,
        ))
    
    # Sort by risk descending
    contributors.sort(key=lambda c: c.risk_dollars, reverse=True)
    
    return contributors[:count]


def aggregate_portfolio(
    account_equity: float,
    open_positions: list[OpenPosition],
    permission_state: Optional[PermissionState] = None,
    config: PortfolioConfig = DEFAULT_PORTFOLIO_CONFIG,
) -> PortfolioSnapshot:
    """
    Aggregate open positions into a PortfolioSnapshot.
    
    Args:
        account_equity: Total account equity
        open_positions: List of open positions
        permission_state: Optional permission state for bucket limit checks
        config: Portfolio configuration
    
    Returns:
        PortfolioSnapshot compatible with Phase 4 sizing engine
    """
    # Initialize accumulators
    total_risk = 0.0
    risk_by_strategy: dict[str, float] = {}
    risk_by_underlying: dict[str, float] = {}
    positions_with_max_loss = 0
    positions_missing_max_loss = 0
    near_expiration_count = 0
    calculation_notes = []
    
    # Aggregate risk from each position
    for pos in open_positions:
        # Check for max loss data
        if pos.per_contract_max_loss > 0:
            positions_with_max_loss += 1
            position_risk = _calculate_position_risk(pos)
            
            # Accumulate totals
            total_risk += position_risk
            
            # By strategy
            if pos.strategy_type not in risk_by_strategy:
                risk_by_strategy[pos.strategy_type] = 0.0
            risk_by_strategy[pos.strategy_type] += position_risk
            
            # By underlying
            if pos.underlying not in risk_by_underlying:
                risk_by_underlying[pos.underlying] = 0.0
            risk_by_underlying[pos.underlying] += position_risk
        else:
            positions_missing_max_loss += 1
            calculation_notes.append(
                f"Position {pos.position_id} missing per_contract_max_loss, excluded from risk"
            )
        
        # Track near-expiration
        if pos.is_near_expiration:
            near_expiration_count += 1
    
    # Calculate percentages
    total_risk_pct = total_risk / account_equity if account_equity > 0 else 0
    
    # Aggregate Greeks
    aggregated_greeks = _aggregate_greeks(open_positions, config)
    
    # Check concentrations
    concentration_warnings = _check_concentration(
        risk_by_underlying,
        risk_by_strategy,
        account_equity,
        permission_state,
        config,
    )
    
    # Get top contributors
    top_contributors = _get_top_contributors(
        open_positions,
        total_risk,
        config.aggregation.top_contributors_count,
    )
    
    # Add summary notes
    calculation_notes.insert(0, f"Aggregated {len(open_positions)} positions")
    calculation_notes.insert(1, f"Total risk: ${total_risk:.2f} ({total_risk_pct:.2%} of equity)")
    
    if near_expiration_count > 0:
        calculation_notes.append(
            f"{near_expiration_count} position(s) within {config.aggregation.near_expiration_days} days of expiration"
        )
    
    # Build diagnostics
    diagnostics = PortfolioDiagnostics(
        total_positions=len(open_positions),
        positions_with_max_loss=positions_with_max_loss,
        positions_missing_max_loss=positions_missing_max_loss,
        top_risk_contributors=tuple(top_contributors),
        concentration_warnings=tuple(concentration_warnings),
        aggregated_greeks=aggregated_greeks,
        near_expiration_positions=near_expiration_count,
        calculation_notes=tuple(calculation_notes),
    )
    
    # Build strategy buckets for Phase 4 compatibility
    strategy_buckets: dict[str, StrategyBucketRisk] = {}
    
    for strategy_type, risk in risk_by_strategy.items():
        risk_pct = risk / account_equity if account_equity > 0 else 0
        
        # Get max allocation from permission state
        strategy_enum = _get_strategy_type_enum(strategy_type)
        if permission_state and strategy_enum:
            constraints = permission_state.get_constraints(strategy_enum)
            max_alloc = constraints.max_alloc_pct if constraints else 0.03
        else:
            max_alloc = 0.03  # Default
        
        # Count positions in this bucket
        bucket_positions = sum(
            1 for p in open_positions
            if p.strategy_type == strategy_type and p.per_contract_max_loss > 0
        )
        
        strategy_buckets[strategy_type] = StrategyBucketRisk(
            strategy_type=strategy_type,
            current_risk=risk,
            current_risk_pct=risk_pct,
            open_positions=bucket_positions,
            max_alloc_pct=max_alloc,
        )
    
    return PortfolioSnapshot(
        account_equity=account_equity,
        current_open_risk=total_risk,
        strategy_buckets=strategy_buckets,
        timestamp=datetime.now(),
    )


def get_portfolio_summary(
    portfolio: PortfolioSnapshot,
    diagnostics: PortfolioDiagnostics,
) -> str:
    """Generate a human-readable portfolio summary."""
    lines = [
        "=" * 50,
        "PORTFOLIO RISK SUMMARY",
        "=" * 50,
        "",
        f"Account Equity: ${portfolio.account_equity:,.2f}",
        f"Total Open Risk: ${portfolio.current_open_risk:,.2f} ({portfolio.current_open_risk_pct:.2%})",
        f"Open Positions: {diagnostics.total_positions}",
        "",
        "Risk by Strategy:",
    ]
    
    for bucket in portfolio.strategy_buckets.values():
        lines.append(
            f"  {bucket.strategy_type}: ${bucket.current_risk:,.2f} "
            f"({bucket.current_risk_pct:.2%}) - {bucket.open_positions} position(s)"
        )
    
    if diagnostics.top_risk_contributors:
        lines.append("")
        lines.append("Top Risk Contributors:")
        for i, c in enumerate(diagnostics.top_risk_contributors, 1):
            lines.append(
                f"  {i}. {c.underlying} ({c.strategy_type}): "
                f"${c.risk_dollars:,.2f} ({c.risk_pct:.1%})"
            )
    
    if diagnostics.concentration_warnings:
        lines.append("")
        lines.append("⚠ Concentration Warnings:")
        for w in diagnostics.concentration_warnings:
            lines.append(f"  - {w.message}")
    
    if diagnostics.aggregated_greeks:
        g = diagnostics.aggregated_greeks
        lines.append("")
        lines.append(f"Portfolio Greeks ({g.greeks_coverage_pct:.0%} coverage):")
        lines.append(f"  Delta: {g.net_delta:+,.0f}")
        lines.append(f"  Gamma: {g.net_gamma:+,.2f}")
        lines.append(f"  Theta: {g.net_theta:+,.2f}/day")
        lines.append(f"  Vega: {g.net_vega:+,.2f}")
    
    if diagnostics.near_expiration_positions > 0:
        lines.append("")
        lines.append(f"⚠ {diagnostics.near_expiration_positions} position(s) near expiration")
    
    return "\n".join(lines)
