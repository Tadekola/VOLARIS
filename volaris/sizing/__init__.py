"""
VOLARIS Position Sizing Engine

Determines contract quantities for approved StrategyCandidate objects.
Enforces portfolio-level risk caps and strategy bucket limits.
"""

from .models import (
    PortfolioSnapshot,
    StrategyBucketRisk,
    SizedTradeIntent,
    SizingRejection,
    SizingDiagnostics,
    RejectionReason,
)
from .config import SizingConfig, DEFAULT_SIZING_CONFIG
from .engine import size_trade, SizingResult

__all__ = [
    # Models
    "PortfolioSnapshot",
    "StrategyBucketRisk",
    "SizedTradeIntent",
    "SizingRejection",
    "SizingDiagnostics",
    "RejectionReason",
    # Config
    "SizingConfig",
    "DEFAULT_SIZING_CONFIG",
    # Engine
    "size_trade",
    "SizingResult",
]
