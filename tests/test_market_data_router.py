"""
Unit Tests for Market Data Router

Tests cover provider selection and configuration.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from unittest.mock import patch

from volaris.market_data import (
    get_provider,
    MarketDataConfig,
    MarketDataCache,
)
from volaris.market_data.router import ProviderType, get_mock_provider
from volaris.market_data.providers.mock_provider import MockProvider
from volaris.market_data.providers.csv_provider import CSVProvider
from volaris.market_data.providers.tradier_provider import TradierProvider
from volaris.market_data.providers.yahoo_provider import YahooProvider


class TestProviderSelection:
    def test_default_is_mock(self):
        provider = get_provider()
        
        assert isinstance(provider, MockProvider)
        assert provider.name == "mock"

    def test_select_mock_provider(self):
        config = MarketDataConfig(provider=ProviderType.MOCK)
        provider = get_provider(config)
        
        assert isinstance(provider, MockProvider)

    def test_select_csv_provider(self):
        config = MarketDataConfig(provider=ProviderType.CSV)
        provider = get_provider(config)
        
        assert isinstance(provider, CSVProvider)

    def test_select_tradier_provider(self):
        config = MarketDataConfig(provider=ProviderType.TRADIER)
        provider = get_provider(config)
        
        assert isinstance(provider, TradierProvider)

    def test_select_yahoo_provider(self):
        config = MarketDataConfig(provider=ProviderType.YAHOO)
        provider = get_provider(config)
        
        assert isinstance(provider, YahooProvider)


class TestConfigFromEnvironment:
    def test_default_config(self):
        config = MarketDataConfig()
        
        assert config.provider == ProviderType.MOCK
        assert config.cache_enabled is True

    @patch.dict(os.environ, {"MARKET_DATA_PROVIDER": "csv"})
    def test_config_from_env_csv(self):
        config = MarketDataConfig.from_env()
        
        assert config.provider == ProviderType.CSV

    @patch.dict(os.environ, {"MARKET_DATA_PROVIDER": "tradier"})
    def test_config_from_env_tradier(self):
        config = MarketDataConfig.from_env()
        
        assert config.provider == ProviderType.TRADIER

    @patch.dict(os.environ, {"MARKET_DATA_PROVIDER": "invalid"})
    def test_config_from_env_invalid_defaults_to_mock(self):
        config = MarketDataConfig.from_env()
        
        assert config.provider == ProviderType.MOCK

    @patch.dict(os.environ, {"MARKET_DATA_CACHE": "false"})
    def test_config_from_env_cache_disabled(self):
        config = MarketDataConfig.from_env()
        
        assert config.cache_enabled is False


class TestCacheSharing:
    def test_shared_cache(self):
        cache = MarketDataCache()
        config = MarketDataConfig(provider=ProviderType.MOCK)
        
        provider = get_provider(config, cache=cache)
        
        # Use provider to populate cache
        provider.get_price_snapshot("SPY")
        
        # Cache should have entries
        assert cache.stats["entries"] > 0

    def test_cache_auto_created(self):
        config = MarketDataConfig(cache_enabled=True)
        provider = get_provider(config)
        
        # Provider should work without explicit cache
        snapshot = provider.get_price_snapshot("SPY")
        assert snapshot is not None


class TestConvenienceFunctions:
    def test_get_mock_provider(self):
        provider = get_mock_provider()
        
        assert isinstance(provider, MockProvider)
        assert provider.is_available


class TestProviderInterface:
    def test_all_providers_implement_interface(self):
        providers = [
            MockProvider(),
            CSVProvider(),
            TradierProvider(),
            YahooProvider(),
        ]
        
        for provider in providers:
            # All should have these properties
            assert hasattr(provider, "name")
            assert hasattr(provider, "is_available")
            
            # All should have these methods
            assert callable(getattr(provider, "get_price_snapshot"))
            assert callable(getattr(provider, "get_volatility_snapshot"))
            assert callable(getattr(provider, "get_option_chain"))
            assert callable(getattr(provider, "get_expirations"))
            assert callable(getattr(provider, "get_event_snapshot"))
            assert callable(getattr(provider, "health_check"))

    def test_all_providers_have_health_check(self):
        providers = [
            MockProvider(),
            CSVProvider(),
            TradierProvider(),
            YahooProvider(),
        ]
        
        for provider in providers:
            health = provider.health_check()
            
            assert "provider" in health
            assert "healthy" in health
            assert isinstance(health["healthy"], bool)


class TestTradierSecurity:
    def test_tradier_without_credentials(self):
        # Without credentials, Tradier should be unavailable but not crash
        provider = TradierProvider()
        
        assert provider.is_available is False
        assert provider.get_price_snapshot("SPY") is None

    def test_tradier_health_check_no_secrets(self):
        provider = TradierProvider()
        health = provider.health_check()
        
        # Health check should NOT expose actual credentials
        assert "has_api_key" in health
        assert "has_account_id" in health
        # These should be booleans, not the actual values
        assert isinstance(health["has_api_key"], bool)
        assert isinstance(health["has_account_id"], bool)


class TestCSVProvider:
    def test_csv_without_path(self):
        provider = CSVProvider()
        
        assert provider.is_available is False

    def test_csv_with_invalid_path(self):
        provider = CSVProvider(data_path="/nonexistent/path")
        
        assert provider.is_available is False
        assert provider.get_price_snapshot("SPY") is None
