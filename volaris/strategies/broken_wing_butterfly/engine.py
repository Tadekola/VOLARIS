"""
Broken-Wing Butterfly Strategy Engine

Main entry point for generating BWB candidates.
Integrates with PermissionState and option chain data.
"""

import sys
import os
from datetime import date
from typing import Optional

# Ensure project root is in path for imports
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from volaris.permissions import PermissionState, StrategyType
from volaris.strategies.iron_condor.models import (
    OptionChainSnapshot,
    StrategyCandidate,
)

from .config import BWBConfig, BWBType, DEFAULT_BWB_CONFIG
from .builder import build_put_bwb, build_call_bwb


def _get_iv_regime(permission_state: PermissionState) -> str:
    """
    Extract IV regime from permission state diagnostics.
    
    Returns one of: 'low_iv', 'normal_iv', 'high_iv', 'stressed_iv'
    """
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("vol_regime", "normal_iv")


def _get_regime_adjustments(permission_state: PermissionState, bwb_type: BWBType) -> list[str]:
    """
    Build list of regime adjustments for diagnostics.
    """
    adjustments = []
    regime_summary = permission_state.diagnostics.regime_summary
    
    vol_regime = regime_summary.get("vol_regime", "normal_iv")
    trend_regime = regime_summary.get("trend_regime", "range_bound")
    
    if vol_regime == "high_iv":
        adjustments.append("HIGH_IV: Targeting credit, body moved further OTM")
    elif vol_regime == "stressed_iv":
        adjustments.append("STRESSED_IV: Wider broken wing, stricter max debit")
    
    if trend_regime == "trending_down" and bwb_type == BWBType.PUT_BWB:
        adjustments.append("TRENDING_DOWN: Put BWB aligned with trend bias")
    elif trend_regime == "trending_up" and bwb_type == BWBType.CALL_BWB:
        adjustments.append("TRENDING_UP: Call BWB aligned with trend bias")
    
    if permission_state.diagnostics.confidence_gate_applied:
        adjustments.append("LOW_CONFIDENCE: Reduced candidates, tighter constraints")
    
    return adjustments


def _filter_expirations(
    chain: OptionChainSnapshot,
    config: BWBConfig,
) -> list[date]:
    """
    Filter expirations to those within acceptable DTE range.
    """
    today = date.today()
    valid_expirations = []
    
    for exp in chain.expirations:
        dte = (exp - today).days
        if config.dte.min_dte <= dte <= config.dte.max_dte:
            valid_expirations.append(exp)
    
    # Sort by proximity to preferred DTE
    valid_expirations.sort(
        key=lambda exp: abs((exp - today).days - config.dte.preferred_dte)
    )
    
    return valid_expirations


def _get_max_candidates(
    permission_state: PermissionState,
    config: BWBConfig,
) -> int:
    """
    Determine maximum candidates to generate based on regime.
    """
    base_max = config.validation.max_candidates_per_expiration
    
    # Reduce candidates if confidence gate is applied
    if permission_state.diagnostics.confidence_gate_applied:
        return max(1, base_max // config.confidence_gate_candidate_divisor)
    
    return base_max


def generate_bwb_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: BWBConfig = DEFAULT_BWB_CONFIG,
    bwb_type: Optional[BWBType] = None,
) -> list[StrategyCandidate]:
    """
    Generate Broken-Wing Butterfly candidates from option chain data.
    
    This is the main entry point for the BWB strategy engine.
    
    Args:
        permission_state: Current permission state from Phase 2
        chain: Option chain snapshot with quotes
        config: BWB configuration (uses defaults if not provided)
        bwb_type: Specific BWB type to generate (None = use config default)
    
    Returns:
        List of valid StrategyCandidate objects (may be empty)
    """
    candidates: list[StrategyCandidate] = []
    
    # Check if BWB is allowed
    if not permission_state.is_allowed(StrategyType.BROKEN_WING_BUTTERFLY):
        return candidates
    
    # Determine which type(s) to generate
    if bwb_type is not None:
        types_to_generate = [bwb_type]
    elif config.generate_both_types:
        types_to_generate = [BWBType.PUT_BWB, BWBType.CALL_BWB]
    else:
        types_to_generate = [config.default_type]
    
    # Extract regime info
    iv_regime = _get_iv_regime(permission_state)
    
    # Filter expirations
    valid_expirations = _filter_expirations(chain, config)
    
    if not valid_expirations:
        return candidates
    
    # Determine max candidates per type
    max_candidates_per_exp = _get_max_candidates(permission_state, config)
    
    # Generate candidates for each type and expiration
    for current_type in types_to_generate:
        regime_adjustments = _get_regime_adjustments(permission_state, current_type)
        
        for expiration in valid_expirations:
            # Build candidate based on type
            if current_type == BWBType.PUT_BWB:
                candidate = build_put_bwb(
                    chain=chain,
                    expiration=expiration,
                    iv_regime=iv_regime,
                    config=config,
                    regime_adjustments=regime_adjustments,
                )
            else:
                candidate = build_call_bwb(
                    chain=chain,
                    expiration=expiration,
                    iv_regime=iv_regime,
                    config=config,
                    regime_adjustments=regime_adjustments,
                )
            
            if candidate is not None:
                candidates.append(candidate)
            
            # Limit candidates per expiration per type
            type_exp_candidates = [
                c for c in candidates
                if c.expiration == expiration
                and c.diagnostics.construction_method.endswith(
                    "put_bwb" if current_type == BWBType.PUT_BWB else "call_bwb"
                )
            ]
            if len(type_exp_candidates) >= max_candidates_per_exp:
                break
    
    return candidates


def generate_put_bwb_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: BWBConfig = DEFAULT_BWB_CONFIG,
) -> list[StrategyCandidate]:
    """
    Generate only Put BWB candidates.
    
    Convenience function for bearish-biased BWBs.
    """
    return generate_bwb_candidates(
        permission_state, chain, config, bwb_type=BWBType.PUT_BWB
    )


def generate_call_bwb_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: BWBConfig = DEFAULT_BWB_CONFIG,
) -> list[StrategyCandidate]:
    """
    Generate only Call BWB candidates.
    
    Convenience function for bullish-biased BWBs.
    """
    return generate_bwb_candidates(
        permission_state, chain, config, bwb_type=BWBType.CALL_BWB
    )
