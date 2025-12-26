"""
Calendar / Diagonal Strategy Engine

Main entry point for generating calendar and diagonal spread candidates.
Integrates with PermissionState and option chain data.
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
    OptionType,
    OptionChainSnapshot,
    StrategyCandidate,
)

from .config import CalendarDiagonalConfig, SpreadType, DEFAULT_CD_CONFIG
from .builder import build_calendar_spread, build_diagonal_spread


def _get_iv_regime(permission_state: PermissionState) -> str:
    """Extract IV regime from permission state diagnostics."""
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("vol_regime", "normal_iv")


def _get_trend_regime(permission_state: PermissionState) -> str:
    """Extract trend regime from permission state diagnostics."""
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("trend_regime", "range_bound")


def _get_regime_adjustments(permission_state: PermissionState) -> list[str]:
    """Build list of regime adjustments for diagnostics."""
    adjustments = []
    regime_summary = permission_state.diagnostics.regime_summary
    
    vol_regime = regime_summary.get("vol_regime", "normal_iv")
    trend_regime = regime_summary.get("trend_regime", "range_bound")
    
    if vol_regime == "low_iv":
        adjustments.append("LOW_IV: Favoring calendars for vega expansion play")
    elif vol_regime == "high_iv":
        adjustments.append("HIGH_IV: Reduced calendar allocation (vega expensive)")
    
    if trend_regime == "trending_up":
        adjustments.append("TRENDING_UP: Favoring bullish diagonals")
    elif trend_regime == "trending_down":
        adjustments.append("TRENDING_DOWN: Favoring bearish diagonals")
    
    if permission_state.diagnostics.confidence_gate_applied:
        adjustments.append("LOW_CONFIDENCE: Reduced candidate count")
    
    return adjustments


def _find_expiration_pairs(
    chain: OptionChainSnapshot,
    config: CalendarDiagonalConfig,
) -> list[tuple[date, date]]:
    """Find valid near/far expiration pairs."""
    today = date.today()
    pairs = []
    
    expirations = sorted(chain.expirations)
    
    for near_exp in expirations:
        near_dte = (near_exp - today).days
        if not (config.dte.near_min_dte <= near_dte <= config.dte.near_max_dte):
            continue
        
        for far_exp in expirations:
            far_dte = (far_exp - today).days
            if not (config.dte.far_min_dte <= far_dte <= config.dte.far_max_dte):
                continue
            
            dte_gap = far_dte - near_dte
            if dte_gap >= config.dte.min_dte_gap:
                pairs.append((near_exp, far_exp))
    
    # Sort by proximity to preferred DTEs
    def score_pair(pair):
        near_dte = (pair[0] - today).days
        far_dte = (pair[1] - today).days
        near_diff = abs(near_dte - config.dte.near_preferred_dte)
        far_diff = abs(far_dte - config.dte.far_preferred_dte)
        return near_diff + far_diff
    
    pairs.sort(key=score_pair)
    return pairs


def _get_max_candidates(
    permission_state: PermissionState,
    config: CalendarDiagonalConfig,
) -> int:
    """Determine maximum candidates to generate."""
    base_max = config.validation.max_candidates_per_pair
    
    if permission_state.diagnostics.confidence_gate_applied:
        return max(1, base_max // config.confidence_gate_candidate_divisor)
    
    return base_max


def generate_calendar_diagonal_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: CalendarDiagonalConfig = DEFAULT_CD_CONFIG,
) -> list[StrategyCandidate]:
    """
    Generate Calendar and Diagonal spread candidates.
    
    Args:
        permission_state: Current permission state from Phase 2
        chain: Option chain snapshot with quotes
        config: Configuration (uses defaults if not provided)
    
    Returns:
        List of valid StrategyCandidate objects (may be empty)
    """
    candidates: list[StrategyCandidate] = []
    
    # Check if allowed
    if not permission_state.is_allowed(StrategyType.CALENDAR_DIAGONAL):
        return candidates
    
    # Get regime info
    iv_regime = _get_iv_regime(permission_state)
    trend_regime = _get_trend_regime(permission_state)
    regime_adjustments = _get_regime_adjustments(permission_state)
    
    # Find expiration pairs
    pairs = _find_expiration_pairs(chain, config)
    if not pairs:
        return candidates
    
    max_per_pair = _get_max_candidates(permission_state, config)
    
    # Determine what to generate based on regime
    generate_calendars = config.generate_calendars
    generate_diagonals = config.generate_diagonals
    
    # In LOW_IV, strongly favor calendars
    if iv_regime == "low_iv":
        generate_calendars = True
    
    # In trending, favor diagonals
    if trend_regime in ("trending_up", "trending_down"):
        generate_diagonals = True
    
    for near_exp, far_exp in pairs:
        pair_candidates = []
        
        # Generate calendars
        if generate_calendars:
            if config.prefer_calls:
                cal = build_calendar_spread(
                    chain, near_exp, far_exp, OptionType.CALL,
                    iv_regime, config, regime_adjustments
                )
                if cal:
                    pair_candidates.append(cal)
            
            if config.prefer_puts and len(pair_candidates) < max_per_pair:
                cal = build_calendar_spread(
                    chain, near_exp, far_exp, OptionType.PUT,
                    iv_regime, config, regime_adjustments
                )
                if cal:
                    pair_candidates.append(cal)
        
        # Generate diagonals
        if generate_diagonals and len(pair_candidates) < max_per_pair:
            # Determine direction from trend
            if trend_regime == "trending_up":
                direction = "bullish"
            elif trend_regime == "trending_down":
                direction = "bearish"
            else:
                direction = "bullish"  # Default
            
            if config.prefer_calls:
                diag = build_diagonal_spread(
                    chain, near_exp, far_exp, OptionType.CALL,
                    direction, iv_regime, config, regime_adjustments
                )
                if diag and len(pair_candidates) < max_per_pair:
                    pair_candidates.append(diag)
            
            if config.prefer_puts and len(pair_candidates) < max_per_pair:
                diag = build_diagonal_spread(
                    chain, near_exp, far_exp, OptionType.PUT,
                    direction, iv_regime, config, regime_adjustments
                )
                if diag:
                    pair_candidates.append(diag)
        
        candidates.extend(pair_candidates[:max_per_pair])
        
        # Limit total candidates
        if len(candidates) >= max_per_pair * 3:
            break
    
    return candidates


def generate_calendar_only(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: CalendarDiagonalConfig = DEFAULT_CD_CONFIG,
) -> list[StrategyCandidate]:
    """Generate only calendar spreads (no diagonals)."""
    from dataclasses import replace
    cal_config = replace(config, generate_calendars=True, generate_diagonals=False)
    return generate_calendar_diagonal_candidates(permission_state, chain, cal_config)


def generate_diagonal_only(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: CalendarDiagonalConfig = DEFAULT_CD_CONFIG,
) -> list[StrategyCandidate]:
    """Generate only diagonal spreads (no calendars)."""
    from dataclasses import replace
    diag_config = replace(config, generate_calendars=False, generate_diagonals=True)
    return generate_calendar_diagonal_candidates(permission_state, chain, diag_config)
