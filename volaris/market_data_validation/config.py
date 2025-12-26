"""
Configuration for Market Data Validation Layer

Defines thresholds, weights, and validation parameters.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PriceValidationConfig:
    """Configuration for price validation."""
    
    divergence_threshold_pct: float = 0.25
    """Maximum acceptable price divergence between providers (%)."""
    
    stale_threshold_seconds: int = 300
    """Maximum age of price data before considered stale (seconds)."""
    
    min_price: float = 0.01
    """Minimum valid spot price."""
    
    max_price: float = 100000.0
    """Maximum valid spot price."""


@dataclass(frozen=True)
class VolatilityValidationConfig:
    """Configuration for volatility validation."""
    
    iv_min: float = 0.01
    """Minimum valid IV (1%)."""
    
    iv_max: float = 3.0
    """Maximum valid IV (300%)."""
    
    iv_divergence_threshold: float = 0.05
    """Maximum IV divergence between providers (absolute)."""
    
    iv_rank_min: float = 0.0
    """Minimum valid IV rank."""
    
    iv_rank_max: float = 1.0
    """Maximum valid IV rank."""


@dataclass(frozen=True)
class ChainValidationConfig:
    """Configuration for option chain validation."""
    
    min_strikes: int = 5
    """Minimum number of strikes required."""
    
    min_dte: int = 1
    """Minimum days to expiration."""
    
    max_dte: int = 365
    """Maximum days to expiration."""
    
    max_bid_ask_spread_pct: float = 0.50
    """Maximum bid-ask spread as percentage of mid (50%)."""
    
    require_both_sides: bool = True
    """Require both calls and puts."""


@dataclass(frozen=True)
class ConfidenceScoringConfig:
    """Configuration for confidence scoring weights."""
    
    price_agreement_weight: float = 35.0
    """Weight for price agreement component (max 35)."""
    
    volatility_quality_weight: float = 25.0
    """Weight for volatility quality component (max 25)."""
    
    chain_integrity_weight: float = 30.0
    """Weight for chain integrity component (max 30)."""
    
    provider_redundancy_weight: float = 10.0
    """Weight for provider redundancy component (max 10)."""
    
    high_threshold: float = 80.0
    """Score threshold for HIGH confidence."""
    
    medium_threshold: float = 50.0
    """Score threshold for MEDIUM confidence (below this is LOW)."""


@dataclass(frozen=True)
class ProviderPriorityConfig:
    """Configuration for provider priority and fallback."""
    
    price_priority: tuple = ("tradier", "yahoo", "mock", "csv")
    """Priority order for price data providers."""
    
    volatility_priority: tuple = ("tradier", "yahoo", "mock", "csv")
    """Priority order for volatility data providers."""
    
    chain_priority: tuple = ("tradier", "yahoo", "mock", "csv")
    """Priority order for option chain providers."""
    
    min_providers_for_high: int = 2
    """Minimum providers for HIGH confidence."""
    
    min_providers_for_medium: int = 1
    """Minimum providers for MEDIUM confidence."""


@dataclass(frozen=True)
class ValidationConfig:
    """Master configuration for market data validation."""
    
    price: PriceValidationConfig = PriceValidationConfig()
    """Price validation settings."""
    
    volatility: VolatilityValidationConfig = VolatilityValidationConfig()
    """Volatility validation settings."""
    
    chain: ChainValidationConfig = ChainValidationConfig()
    """Chain validation settings."""
    
    scoring: ConfidenceScoringConfig = ConfidenceScoringConfig()
    """Confidence scoring weights."""
    
    providers: ProviderPriorityConfig = ProviderPriorityConfig()
    """Provider priority settings."""
    
    strict_mode: bool = False
    """If True, any warning becomes blocking."""


# Default configuration instance
DEFAULT_VALIDATION_CONFIG = ValidationConfig()
