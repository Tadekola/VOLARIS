"""
VOLARIS Portfolio Risk Aggregation Engine

Consolidates open position risk into a PortfolioSnapshot.
Provides risk breakdowns by strategy and underlying,
concentration checks, and optional Greek aggregation.
"""

from .models import (
    OpenPosition,
    AggregatedGreeks,
    PortfolioDiagnostics,
)
from .config import PortfolioConfig, DEFAULT_PORTFOLIO_CONFIG
from .engine import aggregate_portfolio

__all__ = [
    # Models
    "OpenPosition",
    "AggregatedGreeks",
    "PortfolioDiagnostics",
    # Config
    "PortfolioConfig",
    "DEFAULT_PORTFOLIO_CONFIG",
    # Engine
    "aggregate_portfolio",
]
