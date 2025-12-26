"""
Strategy Permissioning Engine

Translates RegimeState into enforceable PermissionState.
This is the main entry point for the permissioning system.
"""

import sys
import os

# Ensure project root is in path for imports
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import RegimeState, EventRisk

from .models import (
    StrategyType,
    StrategyConstraints,
    PortfolioRiskCaps,
    PermissionState,
    PermissionDiagnostics,
)
from .config import PermissionConfig, DEFAULT_CONFIG
from .matrix import (
    lookup_matrix_entry,
    build_display_key,
    get_strategy_multiplier,
    apply_confidence_gate,
    apply_confidence_gate_to_concurrent,
)


# Map StrategyType enum to matrix attribute names
STRATEGY_TO_ATTR = {
    StrategyType.IRON_CONDOR: "iron_condor",
    StrategyType.BROKEN_WING_BUTTERFLY: "broken_wing_butterfly",
    StrategyType.CALENDAR_DIAGONAL: "calendar_diagonal",
    StrategyType.DIRECTIONAL_DEBIT_SPREAD: "directional_debit_spread",
}


def _get_base_constraints(
    strategy: StrategyType,
    config: PermissionConfig,
) -> tuple[float, int, float]:
    """
    Get the base (default) constraints for a strategy.
    
    Returns:
        Tuple of (max_risk_per_trade, max_concurrent, max_alloc)
    """
    defaults = config.strategy_defaults
    
    if strategy == StrategyType.IRON_CONDOR:
        return (
            defaults.ic_max_risk_per_trade,
            defaults.ic_max_concurrent,
            defaults.ic_max_alloc,
        )
    elif strategy == StrategyType.BROKEN_WING_BUTTERFLY:
        return (
            defaults.bwb_max_risk_per_trade,
            defaults.bwb_max_concurrent,
            defaults.bwb_max_alloc,
        )
    elif strategy == StrategyType.CALENDAR_DIAGONAL:
        return (
            defaults.cal_max_risk_per_trade,
            defaults.cal_max_concurrent,
            defaults.cal_max_alloc,
        )
    elif strategy == StrategyType.DIRECTIONAL_DEBIT_SPREAD:
        return (
            defaults.debit_max_risk_per_trade,
            defaults.debit_max_concurrent,
            defaults.debit_max_alloc,
        )
    else:
        raise ValueError(f"Unknown strategy type: {strategy}")


def permission_from_regime(
    regime: RegimeState,
    config: PermissionConfig = DEFAULT_CONFIG,
) -> PermissionState:
    """
    Translate a RegimeState into an enforceable PermissionState.
    
    This is the main entry point for the Strategy Permissioning Engine.
    
    Args:
        regime: The authoritative RegimeState from Phase 1
        config: Permission configuration (uses defaults if not provided)
    
    Returns:
        PermissionState with allowed strategies, constraints, and diagnostics
    """
    # Look up the matrix entry for this regime combination
    entry = lookup_matrix_entry(
        regime.vol_regime,
        regime.trend_regime,
        regime.event_risk,
        config,
    )
    
    # Build diagnostic key
    display_key = build_display_key(
        regime.vol_regime,
        regime.trend_regime,
        regime.event_risk,
    )
    
    # Track reasons and flags
    reasons: list[str] = list(entry.notes)
    blocked_due_to_event = regime.event_risk == EventRisk.AVOID_SHORT_PREMIUM
    confidence_gate_applied = False
    overall_confidence = regime.confidence.overall_confidence
    
    # Process each strategy
    allowed: dict[StrategyType, bool] = {}
    constraints: dict[StrategyType, StrategyConstraints] = {}
    
    for strategy in StrategyType:
        attr_name = STRATEGY_TO_ATTR[strategy]
        
        # Get base values
        base_risk, base_concurrent, base_alloc = _get_base_constraints(
            strategy, config
        )
        
        # Get multiplier from matrix
        multiplier = get_strategy_multiplier(entry, attr_name)
        
        # Apply confidence gate to allocation multiplier
        adj_multiplier, gate_applied = apply_confidence_gate(
            multiplier, overall_confidence, config
        )
        if gate_applied:
            confidence_gate_applied = True
        
        # Apply confidence gate to concurrent trades
        adj_concurrent, _ = apply_confidence_gate_to_concurrent(
            base_concurrent, overall_confidence, config
        )
        
        # Calculate final values
        final_risk = base_risk * adj_multiplier
        final_alloc = base_alloc * adj_multiplier
        final_concurrent = max(1, int(adj_concurrent * adj_multiplier)) if adj_multiplier > 0 else 0
        
        # Determine if strategy is allowed
        is_allowed = adj_multiplier >= config.min_allowed_multiplier
        
        # Build notes for this strategy
        strategy_notes: list[str] = []
        
        if not is_allowed:
            if multiplier == 0.0:
                strategy_notes.append(f"Blocked by regime: {display_key}")
            else:
                strategy_notes.append(f"Below minimum threshold after adjustments")
        else:
            if adj_multiplier < 1.0:
                strategy_notes.append(f"Reduced to {adj_multiplier:.0%} capacity")
            if gate_applied:
                strategy_notes.append("Confidence gate applied")
        
        allowed[strategy] = is_allowed
        constraints[strategy] = StrategyConstraints(
            max_risk_per_trade_pct=final_risk,
            max_concurrent_trades=final_concurrent,
            max_alloc_pct=final_alloc,
            notes=tuple(strategy_notes),
        )
    
    # Add confidence gate reason if applied
    if confidence_gate_applied:
        reasons.append(
            f"Confidence gate applied (confidence={overall_confidence:.2f} < "
            f"{config.confidence_gate.min_regime_confidence})"
        )
    
    # Add event risk reason if blocking
    if blocked_due_to_event:
        reasons.append("Short premium blocked due to AVOID_SHORT_PREMIUM event risk")
    
    # Calculate portfolio risk caps
    portfolio_defaults = config.portfolio_defaults
    portfolio_risk_caps = PortfolioRiskCaps(
        max_total_risk_pct=portfolio_defaults.max_total_risk * entry.total_risk_mult,
        max_short_premium_risk_pct=(
            portfolio_defaults.max_short_premium_risk * entry.short_premium_risk_mult
        ),
        max_long_premium_risk_pct=(
            portfolio_defaults.max_long_premium_risk * entry.long_premium_risk_mult
        ),
    )
    
    # Build regime summary for diagnostics
    regime_summary = {
        "symbol": regime.symbol,
        "vol_regime": regime.vol_regime.value,
        "trend_regime": regime.trend_regime.value,
        "event_risk": regime.event_risk.value,
        "overall_confidence": overall_confidence,
        "overall_risk_multiplier": regime.overall_risk_multiplier,
    }
    
    # Build diagnostics
    diagnostics = PermissionDiagnostics(
        matrix_key=display_key,
        reasons=tuple(reasons),
        blocked_due_to_event_risk=blocked_due_to_event,
        confidence_gate_applied=confidence_gate_applied,
        regime_summary=regime_summary,
    )
    
    return PermissionState(
        allowed=allowed,
        constraints=constraints,
        portfolio_risk_caps=portfolio_risk_caps,
        diagnostics=diagnostics,
    )


def is_strategy_allowed(
    regime: RegimeState,
    strategy: StrategyType,
    config: PermissionConfig = DEFAULT_CONFIG,
) -> bool:
    """
    Quick check if a specific strategy is allowed under current regime.
    
    This is a convenience function for simple yes/no checks without
    computing the full PermissionState.
    
    Args:
        regime: The RegimeState to check against
        strategy: The strategy type to check
        config: Permission configuration
    
    Returns:
        True if the strategy is allowed, False otherwise
    """
    permission = permission_from_regime(regime, config)
    return permission.is_allowed(strategy)


def get_allowed_strategies(
    regime: RegimeState,
    config: PermissionConfig = DEFAULT_CONFIG,
) -> list[StrategyType]:
    """
    Get list of all allowed strategies under current regime.
    
    Args:
        regime: The RegimeState to check against
        config: Permission configuration
    
    Returns:
        List of allowed StrategyType values
    """
    permission = permission_from_regime(regime, config)
    return permission.allowed_strategies
