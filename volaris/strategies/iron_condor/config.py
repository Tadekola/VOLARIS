"""
Configuration for Iron Condor Strategy Engine

All thresholds, deltas, and construction parameters are defined here.
No magic numbers in logic code.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DTEConfig:
    """Days-to-expiration configuration."""
    
    min_dte: int = 30
    """Minimum days to expiration."""
    
    max_dte: int = 60
    """Maximum days to expiration."""
    
    preferred_dte: int = 45
    """Preferred/target DTE for optimal theta decay."""


@dataclass(frozen=True)
class StrikeSelectionConfig:
    """Configuration for short strike selection."""
    
    # Delta-based selection (primary method)
    short_put_delta: float = -0.16
    """Target delta for short put (negative, OTM)."""
    
    short_call_delta: float = 0.16
    """Target delta for short call (positive, OTM)."""
    
    # Delta tolerance for finding strikes
    delta_tolerance: float = 0.05
    """Maximum deviation from target delta."""
    
    # Regime adjustments
    high_iv_delta_adjustment: float = -0.03
    """Move deltas further OTM in HIGH_IV (e.g., -0.16 -> -0.13)."""
    
    stressed_iv_delta_adjustment: float = -0.05
    """Move deltas even further OTM in STRESSED_IV."""
    
    low_confidence_delta_adjustment: float = -0.02
    """Move deltas further OTM when confidence is low."""


@dataclass(frozen=True)
class WingWidthConfig:
    """Configuration for wing (long option) placement."""
    
    min_wing_width: float = 5.0
    """Absolute minimum wing width in dollars."""
    
    default_wing_width: float = 10.0
    """Default wing width when no other constraints apply."""
    
    min_wing_width_ratio: float = 3.0
    """Minimum ratio of wing width to credit received."""
    
    # Regime adjustments
    high_iv_wing_multiplier: float = 1.25
    """Widen wings by this factor in HIGH_IV."""
    
    stressed_iv_wing_multiplier: float = 1.5
    """Widen wings significantly in STRESSED_IV."""
    
    # Symmetry requirements
    max_wing_asymmetry_ratio: float = 1.5
    """Maximum ratio between call and put wing widths."""


@dataclass(frozen=True)
class ValidationConfig:
    """Configuration for candidate validation and rejection."""
    
    min_return_on_risk: float = 0.20
    """Minimum acceptable max_profit / max_loss ratio."""
    
    min_credit: float = 0.50
    """Minimum credit to receive (per contract)."""
    
    max_spread_pct: float = 0.15
    """Maximum bid-ask spread as % of mid price."""
    
    min_probability_of_profit: float = 0.50
    """Minimum estimated POP."""
    
    min_open_interest: int = 10
    """Minimum open interest for each leg."""
    
    # How many candidates to generate per expiration
    max_candidates_per_expiration: int = 3
    """Maximum candidates to generate per expiration."""


@dataclass(frozen=True)
class GreeksEstimationConfig:
    """Configuration for greeks estimation when not provided."""
    
    # Simplified delta estimation parameters
    # These are rough approximations for when greeks aren't available
    atm_call_delta: float = 0.50
    atm_put_delta: float = -0.50
    
    # Delta decay rate per % OTM (simplified model)
    delta_decay_per_pct_otm: float = 0.02
    
    # Theta estimation (% of option value per day, rough)
    theta_pct_per_day: float = 0.02
    
    # Vega estimation ($ per 1% IV change, rough for ATM)
    vega_atm_estimate: float = 0.10


@dataclass(frozen=True)
class IronCondorConfig:
    """
    Complete configuration for Iron Condor generation.
    
    This is the single source of truth for all IC construction parameters.
    """
    
    dte: DTEConfig = DTEConfig()
    strikes: StrikeSelectionConfig = StrikeSelectionConfig()
    wings: WingWidthConfig = WingWidthConfig()
    validation: ValidationConfig = ValidationConfig()
    greeks: GreeksEstimationConfig = GreeksEstimationConfig()
    
    # Confidence gate threshold (from PermissionState)
    confidence_gate_threshold: float = 0.6
    """Below this confidence, reduce candidate count."""
    
    confidence_gate_candidate_divisor: int = 2
    """Divide max candidates by this when confidence is low."""


# Default configuration instance
DEFAULT_IC_CONFIG = IronCondorConfig()
