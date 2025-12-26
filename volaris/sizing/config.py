"""
Configuration for Position Sizing Engine

All risk caps, thresholds, and sizing parameters are defined here.
No magic numbers in logic code.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RiskLimitsConfig:
    """Configuration for risk limits."""
    
    # Per-trade risk limits
    base_max_risk_per_trade_pct: float = 0.015
    """Base maximum risk per trade as % of equity (1.5%)."""
    
    min_risk_per_trade_pct: float = 0.005
    """Minimum risk per trade as % of equity (0.5%)."""
    
    max_risk_per_trade_pct: float = 0.020
    """Hard cap on risk per trade as % of equity (2.0%)."""
    
    # Portfolio-level limits
    max_portfolio_risk_pct: float = 0.07
    """Maximum total portfolio risk as % of equity (7%)."""
    
    portfolio_risk_warning_pct: float = 0.05
    """Warning threshold for portfolio risk (5%)."""
    
    # Default strategy bucket cap (if not specified in PermissionState)
    default_strategy_bucket_pct: float = 0.03
    """Default max allocation per strategy bucket (3%)."""


@dataclass(frozen=True)
class ConfidenceConfig:
    """Configuration for confidence-based adjustments."""
    
    min_confidence_threshold: float = 0.50
    """Below this confidence, reject trades entirely."""
    
    low_confidence_threshold: float = 0.65
    """Below this confidence, apply risk reduction."""
    
    low_confidence_risk_multiplier: float = 0.60
    """Multiply allowed risk by this when confidence is low."""
    
    very_low_confidence_risk_multiplier: float = 0.40
    """Multiply allowed risk by this when confidence is very low."""
    
    very_low_confidence_threshold: float = 0.55
    """Threshold for very low confidence."""


@dataclass(frozen=True)
class ContractSizingConfig:
    """Configuration for contract sizing calculations."""
    
    min_contracts: int = 1
    """Minimum contracts to consider trade valid."""
    
    max_contracts: int = 100
    """Maximum contracts per trade (safety limit)."""
    
    contract_multiplier: int = 100
    """Multiplier to convert per-share values to per-contract."""
    
    round_contracts_down: bool = True
    """Whether to floor contract count (always True for safety)."""


@dataclass(frozen=True)
class SizingConfig:
    """
    Complete configuration for Position Sizing Engine.
    
    Single source of truth for all sizing parameters.
    """
    
    risk_limits: RiskLimitsConfig = RiskLimitsConfig()
    confidence: ConfidenceConfig = ConfidenceConfig()
    contracts: ContractSizingConfig = ContractSizingConfig()
    
    # Apply regime risk multipliers
    apply_regime_multipliers: bool = True
    """Whether to apply RegimeState risk_multipliers to sizing."""
    
    # Strict mode rejects more aggressively
    strict_mode: bool = False
    """In strict mode, any warning becomes a rejection."""


# Default configuration instance
DEFAULT_SIZING_CONFIG = SizingConfig()
