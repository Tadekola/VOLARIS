"""
Configuration for Directional Debit Spread Strategy Engine

All thresholds, strike parameters, and construction rules are defined here.
No magic numbers in logic code.
"""

from dataclasses import dataclass
from enum import Enum


class SpreadDirection(Enum):
    """Direction of the debit spread."""
    
    BULLISH = "bullish"
    """Bull call spread - profits when underlying rises."""
    
    BEARISH = "bearish"
    """Bear put spread - profits when underlying falls."""


@dataclass(frozen=True)
class DTEConfig:
    """Days-to-expiration configuration."""
    
    min_dte: int = 30
    """Minimum days to expiration."""
    
    max_dte: int = 60
    """Maximum days to expiration."""
    
    preferred_dte: int = 45
    """Preferred DTE for optimal balance of theta and movement."""


@dataclass(frozen=True)
class StrikeSelectionConfig:
    """Configuration for strike selection."""
    
    # Long leg (bought option) - near ATM
    long_leg_delta: float = 0.55
    """Target delta for long leg (slightly ITM for higher probability)."""
    
    long_leg_delta_tolerance: float = 0.10
    """Maximum deviation from target delta."""
    
    # Short leg (sold option) - OTM
    short_leg_delta: float = 0.35
    """Target delta for short leg (OTM)."""
    
    short_leg_delta_tolerance: float = 0.10
    """Maximum deviation from target delta."""
    
    # Spread width
    min_spread_width: float = 5.0
    """Minimum spread width in dollars."""
    
    max_spread_width: float = 15.0
    """Maximum spread width in dollars."""
    
    preferred_spread_width: float = 10.0
    """Preferred spread width in dollars."""
    
    # Regime adjustments
    low_iv_width_multiplier: float = 1.25
    """Allow wider spreads in LOW_IV (cheaper convexity)."""
    
    high_iv_width_multiplier: float = 0.75
    """Tighter spreads in HIGH_IV."""


@dataclass(frozen=True)
class DebitLimitsConfig:
    """Configuration for debit/cost limits."""
    
    max_debit_pct_of_width: float = 0.70
    """Maximum debit as % of spread width (e.g., 70%)."""
    
    min_reward_risk_ratio: float = 0.40
    """Minimum max_profit / max_loss ratio."""
    
    ideal_debit_pct: float = 0.50
    """Ideal debit as % of spread width for good RR."""
    
    # Regime adjustments
    high_iv_max_debit_pct: float = 0.60
    """Stricter debit limit in HIGH_IV."""
    
    stressed_iv_max_debit_pct: float = 0.50
    """Even stricter in STRESSED_IV."""


@dataclass(frozen=True)
class ValidationConfig:
    """Configuration for candidate validation."""
    
    min_credit_received: float = 0.10
    """Minimum credit from short leg."""
    
    max_spread_pct: float = 0.15
    """Maximum bid-ask spread as % of mid price."""
    
    min_open_interest: int = 50
    """Minimum open interest for liquidity."""
    
    max_candidates_per_expiration: int = 2
    """Maximum candidates per expiration."""


@dataclass(frozen=True)
class TrendConfig:
    """Configuration for trend-based generation."""
    
    allow_range_bound: bool = False
    """Whether to generate spreads in RANGE_BOUND regime."""
    
    allow_transition: bool = False
    """Whether to generate spreads in TRANSITION regime."""
    
    range_bound_candidate_reduction: float = 0.5
    """Reduce candidates by this factor in RANGE_BOUND."""


@dataclass(frozen=True)
class DirectionalDebitConfig:
    """
    Complete configuration for Directional Debit Spread generation.
    
    Single source of truth for all construction parameters.
    """
    
    dte: DTEConfig = DTEConfig()
    strikes: StrikeSelectionConfig = StrikeSelectionConfig()
    debit: DebitLimitsConfig = DebitLimitsConfig()
    validation: ValidationConfig = ValidationConfig()
    trend: TrendConfig = TrendConfig()
    
    # Confidence gate
    confidence_gate_threshold: float = 0.6
    """Below this confidence, reduce candidate count."""
    
    confidence_gate_candidate_divisor: int = 2
    """Divide max candidates by this when confidence is low."""


# Default configuration instance
DEFAULT_DD_CONFIG = DirectionalDebitConfig()
