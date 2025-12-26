"""
Unit Tests for Tradier Provider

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

from volaris.market_data.providers.tradier_provider import TradierProvider


class TestTradierProviderInit:
    def test_unavailable_without_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = TradierProvider()
            
            assert not provider.is_available
            assert "tradier" in provider.name

    def test_available_with_api_key(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            
            assert provider.is_available

    def test_sandbox_mode_default(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            
            assert "sandbox" in provider.name
            assert provider._sandbox is True

    def test_production_mode(self):
        with patch.dict(os.environ, {
            "TRADIER_API_KEY": "test_key",
            "TRADIER_SANDBOX": "false",
        }):
            provider = TradierProvider()
            
            assert "production" in provider.name
            assert provider._sandbox is False

    def test_explicit_sandbox_override(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider(sandbox=False)
            
            assert provider._sandbox is False


class TestTradierHealthCheck:
    def test_health_check_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = TradierProvider()
            health = provider.health_check()
            
            assert health["healthy"] is False
            assert health["has_api_key"] is False
            assert "not configured" in health["message"].lower()

    def test_health_check_available(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            health = provider.health_check()
            
            assert health["healthy"] is True
            assert health["has_api_key"] is True
            assert health["message"] == "OK"

    def test_health_check_no_secrets_exposed(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "super_secret_key"}):
            provider = TradierProvider()
            health = provider.health_check()
            
            # Ensure actual key is not in health check
            health_str = str(health)
            assert "super_secret_key" not in health_str


class TestTradierPriceSnapshot:
    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_price_snapshot_success(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "quotes": {
                "quote": {
                    "symbol": "SPY",
                    "last": 450.25,
                    "prevclose": 449.50,
                    "high": 452.00,
                    "low": 448.00,
                }
            }
        }
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is not None
            assert snapshot.symbol == "SPY"
            assert snapshot.spot_price == 450.25
            assert snapshot.prev_close == 449.50

    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_price_snapshot_auth_failure(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = False
        mock_response.status_code = 401
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "bad_key"}):
            provider = TradierProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Authentication failed"

    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_price_snapshot_network_error(self, mock_requests):
        import requests as req
        mock_requests.get.side_effect = req.exceptions.ConnectionError()
        mock_requests.exceptions = req.exceptions
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Connection error"

    def test_get_price_snapshot_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = TradierProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None


class TestTradierOptionChain:
    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_option_chain_success(self, mock_requests):
        # Mock quote response for spot price
        quote_response = MagicMock()
        quote_response.ok = True
        quote_response.status_code = 200
        quote_response.json.return_value = {
            "quotes": {"quote": {"symbol": "SPY", "last": 450.0}}
        }
        
        # Mock chain response
        chain_response = MagicMock()
        chain_response.ok = True
        chain_response.status_code = 200
        chain_response.json.return_value = {
            "options": {
                "option": [
                    {
                        "symbol": "SPY250117C00450000",
                        "option_type": "call",
                        "strike": 450.0,
                        "bid": 5.50,
                        "ask": 5.60,
                        "last": 5.55,
                        "volume": 1000,
                        "open_interest": 5000,
                        "greeks": {
                            "delta": 0.50,
                            "gamma": 0.03,
                            "theta": -0.05,
                            "vega": 0.15,
                            "mid_iv": 0.20,
                        }
                    },
                    {
                        "symbol": "SPY250117P00450000",
                        "option_type": "put",
                        "strike": 450.0,
                        "bid": 5.40,
                        "ask": 5.50,
                        "last": 5.45,
                        "volume": 800,
                        "open_interest": 4000,
                        "greeks": {
                            "delta": -0.50,
                            "gamma": 0.03,
                            "theta": -0.04,
                            "vega": 0.15,
                            "mid_iv": 0.20,
                        }
                    }
                ]
            }
        }
        
        mock_requests.get.side_effect = [chain_response, quote_response]
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            chain = provider.get_option_chain("SPY", date(2025, 1, 17))
            
            assert chain is not None
            assert chain.symbol == "SPY"
            assert len(chain.calls) == 1
            assert len(chain.puts) == 1
            assert chain.calls[0].strike == 450.0
            assert chain.calls[0].delta == 0.50

    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_option_chain_empty(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {"options": {"option": []}}
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            chain = provider.get_option_chain("SPY", date(2025, 1, 17))
            
            assert chain is None


class TestTradierExpirations:
    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_expirations_success(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "expirations": {
                "date": ["2025-01-17", "2025-01-24", "2025-01-31"]
            }
        }
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            expirations = provider.get_expirations("SPY")
            
            assert len(expirations) == 3
            assert expirations[0] == date(2025, 1, 17)

    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_get_expirations_single(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "expirations": {"date": "2025-01-17"}  # Single date as string
        }
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            expirations = provider.get_expirations("SPY")
            
            assert len(expirations) == 1

    def test_get_expirations_unavailable(self):
        with patch.dict(os.environ, {}, clear=True):
            provider = TradierProvider()
            expirations = provider.get_expirations("SPY")
            
            assert expirations == []


class TestTradierEventSnapshot:
    def test_event_snapshot_returns_none(self):
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            events = provider.get_event_snapshot()
            
            # Tradier doesn't provide event data
            assert events is None


class TestTradierRateLimiting:
    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_rate_limit_handled(self, mock_requests):
        mock_response = MagicMock()
        mock_response.ok = False
        mock_response.status_code = 429
        mock_requests.get.return_value = mock_response
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider()
            snapshot = provider.get_price_snapshot("SPY")
            
            assert snapshot is None
            assert provider._last_error == "Rate limit exceeded"


class TestTradierCaching:
    @patch("volaris.market_data.providers.tradier_provider.requests")
    def test_cache_stores_result(self, mock_requests):
        from volaris.market_data.cache import MarketDataCache
        
        mock_response = MagicMock()
        mock_response.ok = True
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "quotes": {"quote": {"symbol": "SPY", "last": 450.0}}
        }
        mock_requests.get.return_value = mock_response
        
        cache = MarketDataCache()
        
        with patch.dict(os.environ, {"TRADIER_API_KEY": "test_key"}):
            provider = TradierProvider(cache=cache)
            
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
