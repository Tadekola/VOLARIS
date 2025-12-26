"""
Configuration for Broken-Wing Butterfly Strategy Engine

All thresholds, deltas, and construction parameters are defined here.
No magic numbers in logic code.
"""

from dataclasses import dataclass
from enum import Enum


class BWBType(Enum):
    """Type of Broken-Wing Butterfly."""
    PUT_BWB = "put_bwb"
    """Put BWB - bearish bias, broken wing below body."""
    
    CALL_BWB = "call_bwb"
    """Call BWB - bullish bias, broken wing above body."""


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
    """Configuration for strike selection."""
    
    # Body (short strikes) delta target
    body_delta: float = 0.30
    """Target delta for body strikes (absolute value)."""
    
    delta_tolerance: float = 0.08
    """Maximum deviation from target delta."""
    
    # Wing widths
    near_wing_width: float = 5.0
    """Width of the near (standard) wing in dollars."""
    
    broken_wing_width: float = 10.0
    """Width of the broken (wider) wing in dollars."""
    
    # Broken wing multiplier relative to near wing
    broken_wing_multiplier: float = 2.0
    """Broken wing width = near_wing_width * this multiplier."""
    
    # Regime adjustments
    high_iv_body_delta_adjustment: float = 0.05
    """Move body further OTM in HIGH_IV."""
    
    stressed_iv_broken_wing_multiplier: float = 2.5
    """Wider broken wing in STRESSED_IV."""


@dataclass(frozen=True)
class CostTargetConfig:
    """Configuration for cost/credit targets."""
    
    target_net_cost: float = 0.0
    """Target net cost (0 = even, negative = credit, positive = debit)."""
    
    max_debit: float = 1.00
    """Maximum acceptable net debit per contract."""
    
    ideal_credit: float = 0.25
    """Ideal credit to receive (negative cost)."""
    
    # Regime adjustments
    high_iv_target_credit: float = 0.50
    """In HIGH_IV, target higher credit."""
    
    stressed_iv_max_debit: float = 0.50
    """Stricter max debit in STRESSED_IV."""


@dataclass(frozen=True)
class ValidationConfig:
    """Configuration for candidate validation and rejection."""
    
    min_max_profit: float = 1.00
    """Minimum acceptable max profit per contract."""
    
    max_loss_ratio: float = 5.0
    """Maximum ratio of max_loss to max_profit."""
    
    max_spread_pct: float = 0.20
    """Maximum bid-ask spread as % of mid price."""
    
    min_probability_of_profit: float = 0.40
    """Minimum estimated POP."""
    
    # How many candidates to generate per expiration
    max_candidates_per_expiration: int = 2
    """Maximum candidates to generate per expiration."""


@dataclass(frozen=True)
class BWBConfig:
    """
    Complete configuration for Broken-Wing Butterfly generation.
    
    This is the single source of truth for all BWB construction parameters.
    """
    
    dte: DTEConfig = DTEConfig()
    strikes: StrikeSelectionConfig = StrikeSelectionConfig()
    cost: CostTargetConfig = CostTargetConfig()
    validation: ValidationConfig = ValidationConfig()
    
    # Default BWB type to generate
    default_type: BWBType = BWBType.PUT_BWB
    
    # Generate both put and call BWBs
    generate_both_types: bool = False
    
    # Confidence gate threshold
    confidence_gate_threshold: float = 0.6
    """Below this confidence, reduce candidate count."""
    
    confidence_gate_candidate_divisor: int = 2
    """Divide max candidates by this when confidence is low."""


# Default configuration instance
DEFAULT_BWB_CONFIG = BWBConfig()
