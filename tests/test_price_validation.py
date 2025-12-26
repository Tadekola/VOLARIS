"""
Unit Tests for Price Validation

Tests cover price validation, divergence detection, and reconciliation.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import datetime

from volaris.market_data.models import PriceSnapshot, OHLCBar
from volaris.market_data_validation import (
    ValidationConfig,
    ConfidenceLevel,
    IssueSeverity,
)
from volaris.market_data_validation.validator import validate_price
from volaris.market_data_validation.reconciler import reconcile_prices
from volaris.market_data_validation.config import PriceValidationConfig


def make_price_snapshot(price: float, symbol: str = "SPY") -> PriceSnapshot:
    """Helper to create price snapshot."""
    return PriceSnapshot(
        symbol=symbol,
        timestamp=datetime.now(),
        spot_price=price,
        prev_close=price - 1,
        day_high=price + 2,
        day_low=price - 2,
        historical_ohlc=(),
    )


class TestSinglePriceValidation:
    def test_valid_price(self):
        snapshot = make_price_snapshot(450.0)
        result = validate_price(snapshot, "tradier")
        
        assert result.is_valid
        assert result.selected_price == 450.0
        assert result.selected_provider == "tradier"

    def test_price_too_low(self):
        snapshot = make_price_snapshot(0.001)
        result = validate_price(snapshot, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "PRICE_TOO_LOW" for i in result.issues)

    def test_price_too_high(self):
        snapshot = make_price_snapshot(200000.0)
        result = validate_price(snapshot, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "PRICE_TOO_HIGH" for i in result.issues)

    def test_missing_price(self):
        result = validate_price(None, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "PRICE_MISSING" for i in result.issues)


class TestPriceReconciliation:
    def test_single_provider(self):
        prices = {"tradier": make_price_snapshot(450.0)}
        result = reconcile_prices(prices)
        
        assert result.is_valid
        assert result.selected_price == 450.0
        assert result.selected_provider == "tradier"

    def test_two_providers_agree(self):
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(450.05),
        }
        result = reconcile_prices(prices)
        
        assert result.is_valid
        assert result.max_divergence_pct < 0.25
        # Tradier has priority
        assert result.selected_provider == "tradier"

    def test_two_providers_diverge(self):
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(455.0),  # ~1.1% divergence
        }
        result = reconcile_prices(prices)
        
        assert result.is_valid  # Still valid, just lower confidence
        assert result.max_divergence_pct > 0.25
        assert any(i.code == "PRICE_DIVERGENCE" for i in result.issues)

    def test_provider_priority(self):
        prices = {
            "yahoo": make_price_snapshot(450.0),
            "tradier": make_price_snapshot(451.0),
        }
        result = reconcile_prices(prices)
        
        # Tradier should be selected despite being added second
        assert result.selected_provider == "tradier"
        assert result.selected_price == 451.0

    def test_fallback_on_invalid(self):
        prices = {
            "tradier": make_price_snapshot(0.001),  # Invalid
            "yahoo": make_price_snapshot(450.0),  # Valid
        }
        result = reconcile_prices(prices)
        
        assert result.is_valid
        assert result.selected_provider == "yahoo"
        assert result.selected_price == 450.0

    def test_no_valid_providers(self):
        prices = {
            "tradier": make_price_snapshot(0.001),
            "yahoo": make_price_snapshot(-10.0),
        }
        result = reconcile_prices(prices)
        
        assert not result.is_valid
        assert any(i.code == "NO_VALID_PRICES" for i in result.issues)


class TestPriceScoring:
    def test_full_score_with_agreement(self):
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(450.05),
        }
        result = reconcile_prices(prices)
        
        # Should get close to full 35 points
        assert result.score_contribution >= 30.0

    def test_reduced_score_with_divergence(self):
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(460.0),  # ~2.2% divergence
        }
        result = reconcile_prices(prices)
        
        # Score should be reduced
        assert result.score_contribution < 30.0

    def test_reduced_score_single_provider(self):
        prices = {"tradier": make_price_snapshot(450.0)}
        result = reconcile_prices(prices)
        
        # Slight reduction for single provider
        assert result.score_contribution < 35.0
        assert result.score_contribution > 25.0


class TestCustomConfig:
    def test_custom_divergence_threshold(self):
        config = ValidationConfig(
            price=PriceValidationConfig(divergence_threshold_pct=1.0)  # 1%
        )
        
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(454.0),  # ~0.9% divergence
        }
        result = reconcile_prices(prices, config)
        
        # Should NOT have divergence warning with 1% threshold
        assert not any(i.code == "PRICE_DIVERGENCE" for i in result.issues)

    def test_strict_divergence_threshold(self):
        config = ValidationConfig(
            price=PriceValidationConfig(divergence_threshold_pct=0.05)  # 0.05%
        )
        
        prices = {
            "tradier": make_price_snapshot(450.0),
            "yahoo": make_price_snapshot(450.5),  # ~0.1% divergence
        }
        result = reconcile_prices(prices, config)
        
        # Should have divergence warning
        assert any(i.code == "PRICE_DIVERGENCE" for i in result.issues)
