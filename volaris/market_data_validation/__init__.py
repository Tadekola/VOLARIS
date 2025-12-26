"""
VOLARIS Market Data Validation & Reconciliation Layer

Ensures all market data reaching decision engines is validated,
reconciled across providers, and confidence-scored.

VOLARIS must NEVER consume raw provider data.
Only ValidatedMarketSnapshot objects are allowed.
"""

from .models import (
    ConfidenceLevel,
    ValidationIssue,
    IssueSeverity,
    PriceValidationResult,
    VolatilityValidationResult,
    ChainValidationResult,
    ValidatedMarketSnapshot,
)
from .config import ValidationConfig, DEFAULT_VALIDATION_CONFIG
from .engine import validate_market_data

__all__ = [
    # Models
    "ConfidenceLevel",
    "ValidationIssue",
    "IssueSeverity",
    "PriceValidationResult",
    "VolatilityValidationResult",
    "ChainValidationResult",
    "ValidatedMarketSnapshot",
    # Config
    "ValidationConfig",
    "DEFAULT_VALIDATION_CONFIG",
    # Engine
    "validate_market_data",
]
