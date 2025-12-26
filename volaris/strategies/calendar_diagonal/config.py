"""
Configuration for Calendar / Diagonal Strategy Engine

All thresholds, DTE ranges, and construction parameters are defined here.
No magic numbers in logic code.
"""

from dataclasses import dataclass
from enum import Enum


class SpreadType(Enum):
    """Type of calendar/diagonal spread."""
    
    CALENDAR_CALL = "calendar_call"
    """Call calendar - same strike, different expirations."""
    
    CALENDAR_PUT = "calendar_put"
    """Put calendar - same strike, different expirations."""
    
    DIAGONAL_CALL_BULLISH = "diagonal_call_bullish"
    """Bullish call diagonal - far strike lower than near."""
    
    DIAGONAL_CALL_BEARISH = "diagonal_call_bearish"
    """Bearish call diagonal - far strike higher than near."""
    
    DIAGONAL_PUT_BULLISH = "diagonal_put_bullish"
    """Bullish put diagonal - far strike lower than near."""
    
    DIAGONAL_PUT_BEARISH = "diagonal_put_bearish"
    """Bearish put diagonal - far strike higher than near."""


@dataclass(frozen=True)
class DTEConfig:
    """Days-to-expiration configuration for near and far legs."""
    
    # Near-term leg
    near_min_dte: int = 20
    """Minimum DTE for near-term leg."""
    
    near_max_dte: int = 35
    """Maximum DTE for near-term leg."""
    
    near_preferred_dte: int = 28
    """Preferred DTE for near-term leg."""
    
    # Far-term leg
    far_min_dte: int = 45
    """Minimum DTE for far-term leg."""
    
    far_max_dte: int = 75
    """Maximum DTE for far-term leg."""
    
    far_preferred_dte: int = 56
    """Preferred DTE for far-term leg."""
    
    # Minimum separation
    min_dte_gap: int = 15
    """Minimum DTE gap between near and far legs."""


@dataclass(frozen=True)
class StrikeSelectionConfig:
    """Configuration for strike selection."""
    
    # ATM tolerance
    atm_tolerance_pct: float = 0.02
    """Maximum deviation from ATM for calendar strikes (2%)."""
    
    # Diagonal strike shift
    diagonal_strike_shift: float = 5.0
    """Default strike shift for diagonals in dollars."""
    
    diagonal_shift_pct: float = 0.01
    """Alternative: shift as percentage of spot (1%)."""
    
    # Delta targets for strike selection
    near_leg_delta: float = 0.50
    """Target delta for near-term leg (ATM)."""
    
    far_leg_delta_calendar: float = 0.50
    """Target delta for far-term leg in calendars (same as near)."""
    
    diagonal_delta_shift: float = 0.10
    """Delta shift for diagonal far leg (e.g., 0.50 -> 0.40 or 0.60)."""


@dataclass(frozen=True)
class GreeksThresholdConfig:
    """Configuration for greeks validation."""
    
    min_net_vega: float = 0.01
    """Minimum positive net vega (must be long volatility)."""
    
    max_net_theta_ratio: float = 0.5
    """Max ratio of negative theta to positive vega."""
    
    min_vega_theta_ratio: float = 1.5
    """Minimum ratio of vega to |theta| for favorable structure."""


@dataclass(frozen=True)
class ValidationConfig:
    """Configuration for candidate validation and rejection."""
    
    max_debit_pct: float = 0.03
    """Maximum debit as percentage of underlying price (3%)."""
    
    max_debit_absolute: float = 10.0
    """Maximum absolute debit per contract."""
    
    min_profit_potential_pct: float = 0.25
    """Minimum max_profit / max_loss ratio."""
    
    max_spread_pct: float = 0.15
    """Maximum bid-ask spread as % of mid price."""
    
    # How many candidates to generate per expiration pair
    max_candidates_per_pair: int = 2
    """Maximum candidates per near/far expiration pair."""


@dataclass(frozen=True)
class CalendarDiagonalConfig:
    """
    Complete configuration for Calendar/Diagonal generation.
    
    This is the single source of truth for all construction parameters.
    """
    
    dte: DTEConfig = DTEConfig()
    strikes: StrikeSelectionConfig = StrikeSelectionConfig()
    greeks: GreeksThresholdConfig = GreeksThresholdConfig()
    validation: ValidationConfig = ValidationConfig()
    
    # Default spread types to generate
    generate_calendars: bool = True
    generate_diagonals: bool = True
    
    # Prefer calls or puts (or both)
    prefer_calls: bool = True
    prefer_puts: bool = True
    
    # Confidence gate threshold
    confidence_gate_threshold: float = 0.6
    """Below this confidence, reduce candidate count."""
    
    confidence_gate_candidate_divisor: int = 2
    """Divide max candidates by this when confidence is low."""


# Default configuration instance
DEFAULT_CD_CONFIG = CalendarDiagonalConfig()
