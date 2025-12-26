"""
Permission Matrix Logic

Pure functions for looking up permission multipliers based on regime state.
No side effects — this is a deterministic translation layer.
"""

import sys
import os

# Ensure project root is in path for imports
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import VolatilityRegime, TrendRegime, EventRisk

from .config import (
    PERMISSION_MATRIX,
    MatrixEntry,
    PermissionConfig,
    DEFAULT_CONFIG,
)


def build_matrix_key(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
) -> str:
    """
    Build the lookup key for the permission matrix.
    
    Format: "{VOL_REGIME}|{TREND_REGIME}|{EVENT_RISK}"
    """
    vol_key = vol_regime.name  # e.g., "HIGH_IV"
    trend_key = trend_regime.name  # e.g., "RANGE_BOUND"
    event_key = event_risk.name  # e.g., "NORMAL"
    
    return f"{vol_key}|{trend_key}|{event_key}"


def build_display_key(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
) -> str:
    """
    Build a human-readable key for diagnostics.
    
    Format: "{VOL_REGIME} + {TREND_REGIME} + {EVENT_RISK}"
    """
    return f"{vol_regime.name} + {trend_regime.name} + {event_risk.name}"


def lookup_matrix_entry(
    vol_regime: VolatilityRegime,
    trend_regime: TrendRegime,
    event_risk: EventRisk,
    config: PermissionConfig = DEFAULT_CONFIG,
) -> MatrixEntry:
    """
    Look up the permission matrix entry for a regime combination.
    
    Returns the MatrixEntry with multipliers for each strategy.
    If no exact match is found, returns a conservative fallback.
    """
    key = build_matrix_key(vol_regime, trend_regime, event_risk)
    
    if key in PERMISSION_MATRIX:
        return PERMISSION_MATRIX[key]
    
    # Fallback for unmapped combinations (should not happen with complete matrix)
    # Use conservative defaults
    return MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.3,
        calendar_diagonal=0.5,
        directional_debit_spread=0.5,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.3,
        long_premium_risk_mult=0.5,
        notes=(f"FALLBACK: No matrix entry for {key}",),
    )


def is_short_premium_strategy(strategy_name: str) -> bool:
    """Check if a strategy is a short premium strategy."""
    return strategy_name in ("iron_condor", "broken_wing_butterfly")


def is_long_premium_strategy(strategy_name: str) -> bool:
    """Check if a strategy is a long premium strategy."""
    return strategy_name in ("calendar_diagonal", "directional_debit_spread")


def get_strategy_multiplier(entry: MatrixEntry, strategy_name: str) -> float:
    """
    Get the multiplier for a specific strategy from a matrix entry.
    
    Args:
        entry: The MatrixEntry from the permission matrix
        strategy_name: One of 'iron_condor', 'broken_wing_butterfly', 
                      'calendar_diagonal', 'directional_debit_spread'
    
    Returns:
        The multiplier (0.0 to 1.0) for that strategy
    """
    multiplier_map = {
        "iron_condor": entry.iron_condor,
        "broken_wing_butterfly": entry.broken_wing_butterfly,
        "calendar_diagonal": entry.calendar_diagonal,
        "directional_debit_spread": entry.directional_debit_spread,
    }
    
    if strategy_name not in multiplier_map:
        raise ValueError(f"Unknown strategy: {strategy_name}")
    
    return multiplier_map[strategy_name]


def apply_confidence_gate(
    multiplier: float,
    confidence: float,
    config: PermissionConfig,
) -> tuple[float, bool]:
    """
    Apply confidence gate to a multiplier.
    
    If confidence is below threshold, reduce the multiplier.
    
    Args:
        multiplier: The base multiplier from the matrix
        confidence: The overall regime confidence (0-1)
        config: Permission configuration
    
    Returns:
        Tuple of (adjusted_multiplier, gate_was_applied)
    """
    if confidence < config.confidence_gate.min_regime_confidence:
        adjusted = multiplier * config.confidence_gate.allocation_reduction_multiplier
        return (adjusted, True)
    
    return (multiplier, False)


def apply_confidence_gate_to_concurrent(
    max_concurrent: int,
    confidence: float,
    config: PermissionConfig,
) -> tuple[int, bool]:
    """
    Apply confidence gate to max concurrent trades.
    
    If confidence is below threshold, reduce max concurrent.
    
    Args:
        max_concurrent: The base max concurrent trades
        confidence: The overall regime confidence (0-1)
        config: Permission configuration
    
    Returns:
        Tuple of (adjusted_max_concurrent, gate_was_applied)
    """
    if confidence < config.confidence_gate.min_regime_confidence:
        divisor = config.confidence_gate.concurrent_trades_divisor
        adjusted = max(1, max_concurrent // divisor)
        return (adjusted, True)
    
    return (max_concurrent, False)
