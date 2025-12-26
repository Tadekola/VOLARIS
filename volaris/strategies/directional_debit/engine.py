"""
Directional Debit Spread Strategy Engine

Main entry point for generating directional debit spread candidates.
Integrates with PermissionState, RegimeState, and option chain data.
"""

import sys
import os
from datetime import date
from typing import Optional

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from volaris.permissions import PermissionState, StrategyType
from volaris.strategies.iron_condor.models import (
    OptionChainSnapshot,
    StrategyCandidate,
)

from .config import DirectionalDebitConfig, SpreadDirection, DEFAULT_DD_CONFIG
from .builder import build_bull_call_spread, build_bear_put_spread


def _get_iv_regime(permission_state: PermissionState) -> str:
    """Extract IV regime from permission state diagnostics."""
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("vol_regime", "normal_iv")


def _get_trend_regime(permission_state: PermissionState) -> str:
    """Extract trend regime from permission state diagnostics."""
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("trend_regime", "range_bound")


def _determine_direction(
    permission_state: PermissionState,
    config: DirectionalDebitConfig,
) -> Optional[SpreadDirection]:
    """
    Determine spread direction based on RegimeState trend.
    
    Returns None if direction cannot be determined or is blocked.
    """
    trend_regime = _get_trend_regime(permission_state)
    
    if trend_regime == "trending_up":
        return SpreadDirection.BULLISH
    elif trend_regime == "trending_down":
        return SpreadDirection.BEARISH
    elif trend_regime == "range_bound":
        if config.trend.allow_range_bound:
            return SpreadDirection.BULLISH  # Default to bullish in range
        return None
    elif trend_regime == "transition":
        if config.trend.allow_transition:
            return SpreadDirection.BULLISH
        return None
    
    return None


def _get_regime_adjustments(
    permission_state: PermissionState,
    direction: SpreadDirection,
) -> list[str]:
    """Build list of regime adjustments for diagnostics."""
    adjustments = []
    regime_summary = permission_state.diagnostics.regime_summary
    
    vol_regime = regime_summary.get("vol_regime", "normal_iv")
    trend_regime = regime_summary.get("trend_regime", "range_bound")
    
    # Direction reasoning
    if trend_regime == "trending_up":
        adjustments.append("TRENDING_UP: Bull call spread aligned with uptrend")
    elif trend_regime == "trending_down":
        adjustments.append("TRENDING_DOWN: Bear put spread aligned with downtrend")
    elif trend_regime == "range_bound":
        adjustments.append("RANGE_BOUND: Reduced directional confidence")
    
    # IV adjustments
    if vol_regime == "low_iv":
        adjustments.append("LOW_IV: Wider spreads allowed (cheaper convexity)")
    elif vol_regime == "high_iv":
        adjustments.append("HIGH_IV: Tighter debit limits, narrower spreads")
    elif vol_regime == "stressed_iv":
        adjustments.append("STRESSED_IV: Strict debit limits applied")
    
    if permission_state.diagnostics.confidence_gate_applied:
        adjustments.append("LOW_CONFIDENCE: Reduced candidate count")
    
    return adjustments


def _filter_expirations(
    chain: OptionChainSnapshot,
    config: DirectionalDebitConfig,
) -> list[date]:
    """Filter expirations to those within acceptable DTE range."""
    today = date.today()
    valid = []
    
    for exp in chain.expirations:
        dte = (exp - today).days
        if config.dte.min_dte <= dte <= config.dte.max_dte:
            valid.append(exp)
    
    # Sort by proximity to preferred DTE
    valid.sort(key=lambda exp: abs((exp - today).days - config.dte.preferred_dte))
    
    return valid


def _get_max_candidates(
    permission_state: PermissionState,
    config: DirectionalDebitConfig,
    trend_regime: str,
) -> int:
    """Determine maximum candidates to generate."""
    base_max = config.validation.max_candidates_per_expiration
    
    # Reduce for range_bound
    if trend_regime == "range_bound" and config.trend.allow_range_bound:
        base_max = int(base_max * config.trend.range_bound_candidate_reduction)
        base_max = max(1, base_max)
    
    # Reduce for low confidence
    if permission_state.diagnostics.confidence_gate_applied:
        base_max = max(1, base_max // config.confidence_gate_candidate_divisor)
    
    return base_max


def generate_directional_debit_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: DirectionalDebitConfig = DEFAULT_DD_CONFIG,
    force_direction: Optional[SpreadDirection] = None,
) -> list[StrategyCandidate]:
    """
    Generate Directional Debit Spread candidates.
    
    Args:
        permission_state: Current permission state from Phase 2
        chain: Option chain snapshot with quotes
        config: Configuration (uses defaults if not provided)
        force_direction: Override direction determination (for testing)
    
    Returns:
        List of valid StrategyCandidate objects (may be empty)
    """
    candidates: list[StrategyCandidate] = []
    
    # Check if allowed
    if not permission_state.is_allowed(StrategyType.DIRECTIONAL_DEBIT_SPREAD):
        return candidates
    
    # Determine direction
    if force_direction is not None:
        direction = force_direction
    else:
        direction = _determine_direction(permission_state, config)
    
    if direction is None:
        return candidates
    
    # Get regime info
    iv_regime = _get_iv_regime(permission_state)
    trend_regime = _get_trend_regime(permission_state)
    regime_adjustments = _get_regime_adjustments(permission_state, direction)
    
    # Filter expirations
    valid_expirations = _filter_expirations(chain, config)
    if not valid_expirations:
        return candidates
    
    # Determine max candidates
    max_per_exp = _get_max_candidates(permission_state, config, trend_regime)
    
    # Generate candidates
    for expiration in valid_expirations:
        exp_candidates = []
        
        if direction == SpreadDirection.BULLISH:
            candidate = build_bull_call_spread(
                chain, expiration, iv_regime, config, regime_adjustments
            )
        else:
            candidate = build_bear_put_spread(
                chain, expiration, iv_regime, config, regime_adjustments
            )
        
        if candidate is not None:
            exp_candidates.append(candidate)
        
        candidates.extend(exp_candidates[:max_per_exp])
        
        # Limit total candidates
        if len(candidates) >= max_per_exp * 3:
            break
    
    return candidates


def generate_bull_call_spreads(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: DirectionalDebitConfig = DEFAULT_DD_CONFIG,
) -> list[StrategyCandidate]:
    """Generate only bull call spreads (bullish direction)."""
    return generate_directional_debit_candidates(
        permission_state, chain, config, force_direction=SpreadDirection.BULLISH
    )


def generate_bear_put_spreads(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: DirectionalDebitConfig = DEFAULT_DD_CONFIG,
) -> list[StrategyCandidate]:
    """Generate only bear put spreads (bearish direction)."""
    return generate_directional_debit_candidates(
        permission_state, chain, config, force_direction=SpreadDirection.BEARISH
    )
