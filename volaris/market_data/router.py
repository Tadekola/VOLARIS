"""
Market Data Provider Router

Selects and configures the appropriate market data provider
based on configuration. Supports single providers and combinations.
"""

import os
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import date

from .provider import MarketDataProvider
from .cache import MarketDataCache, CacheConfig
from .models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)


class ProviderType(Enum):
    """Available provider types."""
    MOCK = "mock"
    CSV = "csv"
    TRADIER = "tradier"
    YAHOO = "yahoo"
    PUBLIC = "public"


@dataclass
class MarketDataConfig:
    """Configuration for market data layer."""
    
    provider: ProviderType = ProviderType.MOCK
    """Primary provider to use."""
    
    additional_providers: List[ProviderType] = field(default_factory=list)
    """Additional providers for cross-validation."""
    
    cache_enabled: bool = True
    """Whether to enable caching."""
    
    csv_data_path: Optional[str] = None
    """Path to CSV data directory (for CSV provider)."""
    
    tradier_sandbox: bool = True
    """Use Tradier sandbox environment."""
    
    @classmethod
    def from_env(cls) -> "MarketDataConfig":
        """
        Create config from environment variables.
        
        MARKET_DATA_PROVIDER can be:
        - Single: mock, csv, tradier, yahoo, public
        - Combined: yahoo+tradier, yahoo+tradier+public
        """
        provider_str = os.environ.get("MARKET_DATA_PROVIDER", "mock").lower()
        
        # Parse combined providers (e.g., "yahoo+tradier+public")
        if "+" in provider_str:
            parts = [p.strip() for p in provider_str.split("+")]
            primary = None
            additional = []
            
            for part in parts:
                try:
                    ptype = ProviderType(part)
                    if primary is None:
                        primary = ptype
                    else:
                        additional.append(ptype)
                except ValueError:
                    continue
            
            if primary is None:
                primary = ProviderType.MOCK
        else:
            try:
                primary = ProviderType(provider_str)
            except ValueError:
                primary = ProviderType.MOCK
            additional = []
        
        return cls(
            provider=primary,
            additional_providers=additional,
            cache_enabled=os.environ.get("MARKET_DATA_CACHE", "true").lower() == "true",
            csv_data_path=os.environ.get("MARKET_DATA_CSV_PATH"),
            tradier_sandbox=os.environ.get("TRADIER_SANDBOX", "true").lower() == "true",
        )


DEFAULT_MARKET_DATA_CONFIG = MarketDataConfig()


def _create_provider(
    provider_type: ProviderType,
    config: MarketDataConfig,
    cache: Optional[MarketDataCache],
) -> MarketDataProvider:
    """Create a single provider instance."""
    if provider_type == ProviderType.MOCK:
        from .providers.mock_provider import MockProvider
        return MockProvider(cache=cache)
    
    elif provider_type == ProviderType.CSV:
        from .providers.csv_provider import CSVProvider
        return CSVProvider(
            data_path=config.csv_data_path,
            cache=cache,
        )
    
    elif provider_type == ProviderType.TRADIER:
        from .providers.tradier_provider import TradierProvider
        return TradierProvider(
            sandbox=config.tradier_sandbox,
            cache=cache,
        )
    
    elif provider_type == ProviderType.YAHOO:
        from .providers.yahoo_provider import YahooProvider
        return YahooProvider(cache=cache)
    
    elif provider_type == ProviderType.PUBLIC:
        from .providers.public_provider import PublicProvider
        return PublicProvider(cache=cache)
    
    else:
        from .providers.mock_provider import MockProvider
        return MockProvider(cache=cache)


def get_provider(
    config: MarketDataConfig = DEFAULT_MARKET_DATA_CONFIG,
    cache: Optional[MarketDataCache] = None,
) -> MarketDataProvider:
    """
    Get the configured market data provider.
    
    If multiple providers configured, returns a MultiProvider
    that aggregates data from all sources.
    
    Args:
        config: Market data configuration
        cache: Optional shared cache instance
    
    Returns:
        Configured MarketDataProvider instance
    """
    if cache is None and config.cache_enabled:
        cache = MarketDataCache()
    
    # Single provider
    if not config.additional_providers:
        return _create_provider(config.provider, config, cache)
    
    # Multiple providers - return aggregating provider
    providers = [_create_provider(config.provider, config, cache)]
    for ptype in config.additional_providers:
        providers.append(_create_provider(ptype, config, cache))
    
    return MultiProvider(providers, cache=cache)


def get_providers(
    config: MarketDataConfig = DEFAULT_MARKET_DATA_CONFIG,
    cache: Optional[MarketDataCache] = None,
) -> Dict[str, MarketDataProvider]:
    """
    Get all configured providers as a dictionary.
    
    Useful for Phase 8.6 validation which needs data from
    multiple providers for cross-validation.
    
    Args:
        config: Market data configuration
        cache: Optional shared cache instance
    
    Returns:
        Dictionary of provider_name -> provider instance
    """
    if cache is None and config.cache_enabled:
        cache = MarketDataCache()
    
    providers = {}
    
    # Primary provider
    primary = _create_provider(config.provider, config, cache)
    providers[primary.name] = primary
    
    # Additional providers
    for ptype in config.additional_providers:
        provider = _create_provider(ptype, config, cache)
        providers[provider.name] = provider
    
    return providers


def get_mock_provider() -> MarketDataProvider:
    """Convenience function to get mock provider."""
    from .providers.mock_provider import MockProvider
    return MockProvider()


class MultiProvider(MarketDataProvider):
    """
    Aggregating provider that combines data from multiple sources.
    
    Returns data from the first available provider for each request.
    Useful when you want automatic fallback behavior.
    
    For cross-validation, use get_providers() instead.
    """
    
    def __init__(
        self,
        providers: List[MarketDataProvider],
        cache: Optional[MarketDataCache] = None,
    ):
        self._providers = providers
        self._cache = cache
    
    @property
    def name(self) -> str:
        names = [p.name for p in self._providers if p.is_available]
        return f"multi({'+'.join(names)})"
    
    @property
    def is_available(self) -> bool:
        return any(p.is_available for p in self._providers)
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """Get price from first available provider."""
        for provider in self._providers:
            if provider.is_available:
                result = provider.get_price_snapshot(symbol)
                if result:
                    return result
        return None
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """Get volatility from first available provider."""
        for provider in self._providers:
            if provider.is_available:
                result = provider.get_volatility_snapshot(symbol)
                if result:
                    return result
        return None
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """Get chain from first available provider."""
        for provider in self._providers:
            if provider.is_available:
                result = provider.get_option_chain(symbol, expiration)
                if result:
                    return result
        return None
    
    def get_expirations(self, symbol: str) -> List[date]:
        """Get expirations from first available provider."""
        for provider in self._providers:
            if provider.is_available:
                result = provider.get_expirations(symbol)
                if result:
                    return result
        return []
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """Get events from first available provider."""
        for provider in self._providers:
            if provider.is_available:
                result = provider.get_event_snapshot()
                if result:
                    return result
        return None
    
    def health_check(self) -> dict:
        """Check health of all providers."""
        return {
            "provider": self.name,
            "healthy": self.is_available,
            "message": "OK" if self.is_available else "No providers available",
            "providers": [p.health_check() for p in self._providers],
        }
