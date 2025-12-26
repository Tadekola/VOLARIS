"""
Unit Tests for Public.com Provider

Tests use mocked HTTP responses - no actual API calls required.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from unittest.mock import patch, MagicMock
from datetime import date, datetime

from volaris.market_data.providers.public_provider import PublicProvider


class TestPublicProviderInit:
    def test_unavailable_without_token(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = PublicProvider()
            
            assert not provider.is_available
            assert provider.name == "public"

    def test_available_with_token(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            
            assert provider.is_available


class TestPublicHealthCheck:
    def test_health_check_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = PublicProvider()
            health = provider.health_check()
            
            assert health["healthy"] is False
            assert health["has_access_token"] is False
            assert "not configured" in health["message"].lower()

    def test_health_check_available(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            health = provider.health_check()
            
            assert health["healthy"] is True
            assert health["has_access_token"] is True
            assert health["message"] == "OK"

    def test_health_check_no_secrets_exposed(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "super_secret_token"}):
            provider = PublicProvider()
            health = provider.health_check()
            
            # Ensure actual token is not in health check
            health_str = str(health)
            assert "super_secret_token" not in health_str

    def test_health_check_shows_capabilities(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            health = provider.health_check()
            
            assert "capabilities" in health
            assert "quotes" in health["capabilities"]


class TestPublicPriceSnapshot:
    @patch("volaris.market_data.providers.public_provider.requests")
    def test_get_price_snapshot_success(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "quote": {
                "symbol": "SPY",
                "last_price": 450.25,
                "previous_close": 449.50,
                "high": 452.00,
                "low": 448.00,
            }
        }
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is not None
            assert snapshot.symbol == "SPY"
            assert snapshot.spot_price == 450.25
            assert snapshot.prev_close == 449.50

    @patch("volaris.market_data.providers.public_provider.requests")
    def test_get_price_snapshot_alternate_fields(self, mock_requests):
        # Test with different field names
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "lastPrice": 450.25,
            "prevClose": 449.50,
            "dayHigh": 452.00,
            "dayLow": 448.00,
        }
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is not None
            assert snapshot.spot_price == 450.25

    @patch("volaris.market_data.providers.public_provider.requests")
    def test_get_price_snapshot_auth_failure(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = False
        mock_response.status_code = 401
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "bad_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Authentication failed"

    @patch("volaris.market_data.providers.public_provider.requests")
    def test_get_price_snapshot_network_error(self, mock_requests):
        import requests as req
        mock_requests.get.side_effect = req.exceptions.ConnectionError()
        mock_requests.exceptions = req.exceptions
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Connection error"

    def test_get_price_snapshot_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None


class TestPublicNoOptionSupport:
    def test_get_volatility_returns_none(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            vol = provider.get_volatility_snapshot("SPY")
            
            # Public.com doesn't provide volatility
            assert vol is None

    def test_get_option_chain_returns_none(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            chain = provider.get_option_chain("SPY", date(2025, 1, 17))
            
            # Public.com doesn't provide chains
            assert chain is None

    def test_get_expirations_returns_empty(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            expirations = provider.get_expirations("SPY")
            
            # Public.com doesn't provide options data
            assert expirations == []

    def test_get_event_snapshot_returns_none(self):
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            events = provider.get_event_snapshot()
            
            # Public.com doesn't provide events
            assert events is None


class TestPublicRateLimiting:
    @patch("volaris.market_data.providers.public_provider.requests")
    def test_rate_limit_handled(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = False
        mock_response.status_code = 429
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Rate limit exceeded"


class TestPublicCaching:
    @patch("volaris.market_data.providers.public_provider.requests")
    def test_cache_stores_result(self, mock_requests):
        from volaris.market_data.cache import MarketDataCache
        
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {"last_price": 450.0}
        mock_requests.get.return_value = mock_response
        
        cache = MarketDataCache()
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider(cache=cache)
            
            # First call - should store in cache
            snapshot1 = provider.get_price_snapshot("SPY")
            assert snapshot1 is not None
            assert snapshot1.spot_price == 450.0
            
            # Verify cache has entry
            assert cache.stats["entries"] > 0
            
            # Second call - verify same result
            snapshot2 = provider.get_price_snapshot("SPY")
            assert snapshot2 is not None
            assert snapshot1.spot_price == snapshot2.spot_price


class TestPublicErrorHandling:
    @patch("volaris.market_data.providers.public_provider.requests")
    def test_invalid_json_handled(self, mock_requests):
        import requests as req
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.side_effect = ValueError("Invalid JSON")
        mock_requests.get.return_value = mock_response
        mock_requests.exceptions = req.exceptions
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            # Should return None gracefully (ValueError caught)
            assert snapshot is None

    @patch("volaris.market_data.providers.public_provider.requests")
    def test_empty_response_handled(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            # Empty response should return None gracefully
            assert snapshot is None

    @patch("volaris.market_data.providers.public_provider.requests")
    def test_zero_price_rejected(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {"last_price": 0}
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"PUBLIC_ACCESS_TOKEN": "test_token"}):
            provider = PublicProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            # Zero price should be rejected
            assert snapshot is None
