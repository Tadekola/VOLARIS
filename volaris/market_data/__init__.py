"""
VOLARIS Market Data Layer (Read-Only)

Provides standardized market data snapshots to VOLARIS decision engines.
Broker-agnostic interface with multiple provider implementations.

NOTE: This layer is READ-ONLY. No trade execution.
"""

from .models import (
    OHLCBar,
    OptionContract,
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    UpcomingEvent,
    EventSnapshot,
    EventRiskLevel,
)
from .provider import MarketDataProvider
from .router import get_provider, MarketDataConfig, DEFAULT_MARKET_DATA_CONFIG
from .cache import MarketDataCache

__all__ = [
    # Models
    "OHLCBar",
    "OptionContract",
    "PriceSnapshot",
    "VolatilitySnapshot",
    "OptionChainSnapshot",
    "UpcomingEvent",
    "EventSnapshot",
    "EventRiskLevel",
    # Provider interface
    "MarketDataProvider",
    # Router
    "get_provider",
    "MarketDataConfig",
    "DEFAULT_MARKET_DATA_CONFIG",
    # Cache
    "MarketDataCache",
]
