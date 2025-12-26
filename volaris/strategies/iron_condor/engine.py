"""
Iron Condor Strategy Engine

Main entry point for generating Iron Condor candidates.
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

from .models import (
    OptionChainSnapshot,
    StrategyCandidate,
)
from .config import IronCondorConfig, DEFAULT_IC_CONFIG
from .builder import build_iron_condor


def _get_iv_regime(permission_state: PermissionState) -> str:
    """
    Extract IV regime from permission state diagnostics.
    
    Returns one of: 'low_iv', 'normal_iv', 'high_iv', 'stressed_iv'
    """
    regime_summary = permission_state.diagnostics.regime_summary
    return regime_summary.get("vol_regime", "normal_iv")


def _get_regime_adjustments(permission_state: PermissionState) -> list[str]:
    """
    Build list of regime adjustments for diagnostics.
    """
    adjustments = []
    regime_summary = permission_state.diagnostics.regime_summary
    
    vol_regime = regime_summary.get("vol_regime", "normal_iv")
    trend_regime = regime_summary.get("trend_regime", "range_bound")
    
    if vol_regime == "high_iv":
        adjustments.append("HIGH_IV: Widened wings, moved strikes further OTM")
    elif vol_regime == "stressed_iv":
        adjustments.append("STRESSED_IV: Maximum wing width, very conservative strikes")
    elif vol_regime == "low_iv":
        adjustments.append("LOW_IV: Standard wing width (premium is cheap)")
    
    if trend_regime in ("trending_up", "trending_down"):
        adjustments.append(f"{trend_regime.upper()}: Reduced candidate count due to trend")
    
    if permission_state.diagnostics.confidence_gate_applied:
        adjustments.append("LOW_CONFIDENCE: Further OTM strikes, fewer candidates")
    
    return adjustments


def _filter_expirations(
    chain: OptionChainSnapshot,
    config: IronCondorConfig,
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
    config: IronCondorConfig,
) -> int:
    """
    Determine maximum candidates to generate based on regime.
    """
    base_max = config.validation.max_candidates_per_expiration
    
    # Reduce candidates if confidence gate is applied
    if permission_state.diagnostics.confidence_gate_applied:
        return max(1, base_max // config.confidence_gate_candidate_divisor)
    
    return base_max


def generate_iron_condor_candidates(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    config: IronCondorConfig = DEFAULT_IC_CONFIG,
) -> list[StrategyCandidate]:
    """
    Generate Iron Condor candidates from option chain data.
    
    This is the main entry point for the IC strategy engine.
    
    Args:
        permission_state: Current permission state from Phase 2
        chain: Option chain snapshot with quotes
        config: IC configuration (uses defaults if not provided)
    
    Returns:
        List of valid StrategyCandidate objects (may be empty)
    """
    candidates: list[StrategyCandidate] = []
    
    # Check if IC is allowed
    if not permission_state.is_allowed(StrategyType.IRON_CONDOR):
        return candidates
    
    # Get IC constraints
    ic_constraints = permission_state.get_constraints(StrategyType.IRON_CONDOR)
    
    # Extract regime info
    iv_regime = _get_iv_regime(permission_state)
    regime_adjustments = _get_regime_adjustments(permission_state)
    
    # Filter expirations
    valid_expirations = _filter_expirations(chain, config)
    
    if not valid_expirations:
        return candidates
    
    # Determine max candidates
    max_candidates_per_exp = _get_max_candidates(permission_state, config)
    
    # Generate candidates for each expiration
    for expiration in valid_expirations:
        # Build candidate
        candidate = build_iron_condor(
            chain=chain,
            expiration=expiration,
            iv_regime=iv_regime,
            config=config,
            regime_adjustments=regime_adjustments,
        )
        
        if candidate is not None:
            candidates.append(candidate)
        
        # Limit candidates per expiration
        exp_candidates = [c for c in candidates if c.expiration == expiration]
        if len(exp_candidates) >= max_candidates_per_exp:
            break
    
    return candidates


def generate_iron_condor_with_params(
    permission_state: PermissionState,
    chain: OptionChainSnapshot,
    target_expiration: Optional[date] = None,
    target_put_delta: Optional[float] = None,
    target_call_delta: Optional[float] = None,
    target_wing_width: Optional[float] = None,
    config: IronCondorConfig = DEFAULT_IC_CONFIG,
) -> Optional[StrategyCandidate]:
    """
    Generate a specific Iron Condor with custom parameters.
    
    Allows overriding default strike selection for specific needs.
    
    Args:
        permission_state: Current permission state
        chain: Option chain snapshot
        target_expiration: Specific expiration to use (None = use preferred)
        target_put_delta: Override short put delta
        target_call_delta: Override short call delta
        target_wing_width: Override wing width
        config: Base configuration
    
    Returns:
        Single StrategyCandidate or None if construction fails
    """
    # Check permission
    if not permission_state.is_allowed(StrategyType.IRON_CONDOR):
        return None
    
    # Determine expiration
    if target_expiration is None:
        valid_expirations = _filter_expirations(chain, config)
        if not valid_expirations:
            return None
        target_expiration = valid_expirations[0]  # Use best match
    
    # Create modified config if parameters provided
    if target_put_delta is not None or target_call_delta is not None:
        from dataclasses import replace
        
        strikes_config = config.strikes
        if target_put_delta is not None:
            strikes_config = replace(strikes_config, short_put_delta=target_put_delta)
        if target_call_delta is not None:
            strikes_config = replace(strikes_config, short_call_delta=target_call_delta)
        
        config = replace(config, strikes=strikes_config)
    
    if target_wing_width is not None:
        from dataclasses import replace
        
        wings_config = replace(
            config.wings,
            min_wing_width=target_wing_width,
            default_wing_width=target_wing_width,
        )
        config = replace(config, wings=wings_config)
    
    # Get regime info
    iv_regime = _get_iv_regime(permission_state)
    regime_adjustments = _get_regime_adjustments(permission_state)
    
    # Build candidate
    return build_iron_condor(
        chain=chain,
        expiration=target_expiration,
        iv_regime=iv_regime,
        config=config,
        regime_adjustments=regime_adjustments,
    )
