"""
Configuration for Portfolio Risk Aggregation Engine

All concentration thresholds and aggregation parameters are defined here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ConcentrationConfig:
    """Configuration for concentration limits."""
    
    max_underlying_risk_pct: float = 0.03
    """Maximum risk in any single underlying as % of equity (3%)."""
    
    underlying_warning_pct: float = 0.025
    """Warning threshold for underlying concentration (2.5%)."""
    
    max_strategy_risk_pct: float = 0.04
    """Maximum risk in any strategy bucket as % of equity (4%)."""
    
    strategy_warning_pct: float = 0.03
    """Warning threshold for strategy concentration (3%)."""


@dataclass(frozen=True)
class AggregationConfig:
    """Configuration for aggregation behavior."""
    
    require_max_loss: bool = False
    """If True, reject positions without per_contract_max_loss."""
    
    top_contributors_count: int = 3
    """Number of top risk contributors to report."""
    
    near_expiration_days: int = 7
    """Days threshold for near-expiration warnings."""
    
    aggregate_greeks: bool = True
    """Whether to aggregate Greeks if available."""
    
    contract_multiplier: int = 100
    """Multiplier for per-share to per-contract conversion."""


@dataclass(frozen=True)
class PortfolioConfig:
    """
    Complete configuration for Portfolio Risk Aggregation.
    
    Single source of truth for all aggregation parameters.
    """
    
    concentration: ConcentrationConfig = ConcentrationConfig()
    aggregation: AggregationConfig = AggregationConfig()


# Default configuration instance
DEFAULT_PORTFOLIO_CONFIG = PortfolioConfig()
