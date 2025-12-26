"""
Unit Tests for Mock Market Data Provider

Tests cover snapshot generation and data consistency.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import date, timedelta

from volaris.market_data import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
    EventRiskLevel,
)
from volaris.market_data.providers.mock_provider import MockProvider
from volaris.market_data.cache import MarketDataCache, CacheConfig


class TestMockProviderBasic:
    def test_provider_name(self):
        provider = MockProvider()
        assert provider.name == "mock"

    def test_provider_is_available(self):
        provider = MockProvider()
        assert provider.is_available

    def test_health_check(self):
        provider = MockProvider()
        health = provider.health_check()
        
        assert health["provider"] == "mock"
        assert health["healthy"] is True


class TestPriceSnapshot:
    def test_get_price_snapshot_spy(self):
        provider = MockProvider()
        snapshot = provider.get_price_snapshot("SPY")
        
        assert snapshot is not None
        assert isinstance(snapshot, PriceSnapshot)
        assert snapshot.symbol == "SPY"
        assert snapshot.spot_price == 450.0

    def test_get_price_snapshot_unknown_symbol(self):
        provider = MockProvider()
        snapshot = provider.get_price_snapshot("UNKNOWN")
        
        assert snapshot is not None
        assert snapshot.symbol == "UNKNOWN"
        assert snapshot.spot_price == 100.0  # Default

    def test_price_snapshot_has_historical(self):
        provider = MockProvider()
        snapshot = provider.get_price_snapshot("SPY")
        
        assert len(snapshot.historical_ohlc) > 0

    def test_price_snapshot_has_atr(self):
        provider = MockProvider()
        snapshot = provider.get_price_snapshot("SPY")
        
        assert snapshot.atr is not None
        assert snapshot.atr > 0

    def test_price_snapshot_serialization(self):
        provider = MockProvider()
        snapshot = provider.get_price_snapshot("SPY")
        
        d = snapshot.to_dict()
        
        assert "symbol" in d
        assert "spot_price" in d
        assert "atr" in d


class TestVolatilitySnapshot:
    def test_get_volatility_snapshot(self):
        provider = MockProvider()
        snapshot = provider.get_volatility_snapshot("SPY")
        
        assert snapshot is not None
        assert isinstance(snapshot, VolatilitySnapshot)
        assert snapshot.symbol == "SPY"

    def test_volatility_has_iv_metrics(self):
        provider = MockProvider()
        snapshot = provider.get_volatility_snapshot("SPY")
        
        assert 0 <= snapshot.iv_current <= 1
        assert 0 <= snapshot.iv_rank <= 1
        assert 0 <= snapshot.iv_percentile <= 1

    def test_volatility_has_term_structure(self):
        provider = MockProvider()
        snapshot = provider.get_volatility_snapshot("SPY")
        
        assert len(snapshot.term_structure) > 0
        # Term structure keys are DTE integers
        for dte in snapshot.term_structure:
            assert isinstance(dte, int)

    def test_volatility_iv_hv_ratio(self):
        provider = MockProvider()
        snapshot = provider.get_volatility_snapshot("SPY")
        
        assert snapshot.iv_hv_ratio is not None
        assert snapshot.iv_hv_ratio > 0


class TestOptionChainSnapshot:
    def test_get_option_chain(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        
        assert chain is not None
        assert isinstance(chain, OptionChainSnapshot)
        assert chain.symbol == "SPY"
        assert chain.expiration == expiration

    def test_chain_has_calls_and_puts(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        
        assert len(chain.calls) > 0
        assert len(chain.puts) > 0

    def test_chain_has_spot_price(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        
        assert chain.spot_price > 0

    def test_chain_atm_strike(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        
        assert chain.atm_strike is not None
        # ATM should be close to spot
        assert abs(chain.atm_strike - chain.spot_price) < chain.spot_price * 0.05

    def test_chain_get_call(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        strike = chain.atm_strike
        
        call = chain.get_call(strike)
        
        assert call is not None
        assert call.strike == strike

    def test_option_contract_has_greeks(self):
        provider = MockProvider()
        expiration = date.today() + timedelta(days=45)
        
        chain = provider.get_option_chain("SPY", expiration)
        call = chain.calls[len(chain.calls) // 2]  # Middle strike
        
        assert call.delta is not None
        assert call.gamma is not None
        assert call.theta is not None
        assert call.vega is not None


class TestExpirations:
    def test_get_expirations(self):
        provider = MockProvider()
        expirations = provider.get_expirations("SPY")
        
        assert len(expirations) > 0
        assert all(isinstance(exp, date) for exp in expirations)

    def test_expirations_are_sorted(self):
        provider = MockProvider()
        expirations = provider.get_expirations("SPY")
        
        assert expirations == sorted(expirations)

    def test_expirations_are_future(self):
        provider = MockProvider()
        expirations = provider.get_expirations("SPY")
        
        today = date.today()
        assert all(exp > today for exp in expirations)


class TestEventSnapshot:
    def test_get_event_snapshot(self):
        provider = MockProvider()
        snapshot = provider.get_event_snapshot()
        
        assert snapshot is not None
        assert isinstance(snapshot, EventSnapshot)

    def test_event_has_upcoming_events(self):
        provider = MockProvider()
        snapshot = provider.get_event_snapshot()
        
        assert len(snapshot.upcoming_events) > 0

    def test_event_has_risk_level(self):
        provider = MockProvider()
        snapshot = provider.get_event_snapshot()
        
        assert snapshot.event_risk in EventRiskLevel


class TestCaching:
    def test_cache_hit(self):
        cache = MarketDataCache()
        provider = MockProvider(cache=cache)
        
        # First call
        snapshot1 = provider.get_price_snapshot("SPY")
        
        # Second call should hit cache
        snapshot2 = provider.get_price_snapshot("SPY")
        
        assert cache.stats["hits"] >= 1

    def test_cache_disabled(self):
        cache = MarketDataCache(CacheConfig(enabled=False))
        provider = MockProvider(cache=cache)
        
        snapshot1 = provider.get_price_snapshot("SPY")
        snapshot2 = provider.get_price_snapshot("SPY")
        
        # Cache disabled, no hits
        assert cache.stats["hits"] == 0
