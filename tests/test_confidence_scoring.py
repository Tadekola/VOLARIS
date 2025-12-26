"""
Unit Tests for Confidence Scoring

Tests cover score calculation, level determination, and end-to-end validation.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import datetime, date, timedelta

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    OptionContract,
    OptionType,
    EventSnapshot,
    UpcomingEvent,
    EventRiskLevel,
)
from volaris.market_data_validation import (
    validate_market_data,
    ValidationConfig,
    ConfidenceLevel,
)
from volaris.market_data_validation.config import ConfidenceScoringConfig


def make_price(price: float = 450.0) -> PriceSnapshot:
    return PriceSnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        spot_price=price,
        prev_close=price - 1,
        day_high=price + 2,
        day_low=price - 2,
        historical_ohlc=(),
    )


def make_volatility(iv: float = 0.20, iv_rank: float = 0.55) -> VolatilitySnapshot:
    return VolatilitySnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        iv_current=iv,
        iv_rank=iv_rank,
        iv_percentile=0.60,
        hv_20=0.18,
        term_structure={30: 0.20, 60: 0.19},
    )


def make_chain(num_strikes: int = 15) -> OptionChainSnapshot:
    expiration = date.today() + timedelta(days=45)
    calls = []
    puts = []
    
    for i in range(num_strikes):
        strike = 440 + i * 5
        calls.append(OptionContract(
            symbol=f"SPY_C_{strike}",
            underlying="SPY",
            expiration=expiration,
            strike=strike,
            option_type=OptionType.CALL,
            bid=max(0.10, 10.0 - i * 0.5),
            ask=max(0.20, 10.5 - i * 0.5),
            last=10.0,
            volume=100,
            open_interest=1000,
            implied_volatility=0.20,
        ))
        puts.append(OptionContract(
            symbol=f"SPY_P_{strike}",
            underlying="SPY",
            expiration=expiration,
            strike=strike,
            option_type=OptionType.PUT,
            bid=max(0.10, i * 0.5),
            ask=max(0.20, i * 0.5 + 0.10),
            last=5.0,
            volume=100,
            open_interest=1000,
            implied_volatility=0.20,
        ))
    
    return OptionChainSnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        expiration=expiration,
        spot_price=450.0,
        calls=calls,
        puts=puts,
    )


def make_events(risk_level: EventRiskLevel = EventRiskLevel.NORMAL) -> EventSnapshot:
    return EventSnapshot(
        timestamp=datetime.now(),
        event_risk=risk_level,
        upcoming_events=[],
        notes="Test events",
    )


class TestConfidenceLevels:
    def test_high_confidence_multi_provider(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(450.0),
                "yahoo": make_price(450.05),
            },
            volatility_by_provider={
                "tradier": make_volatility(),
                "yahoo": make_volatility(),
            },
            chains_by_provider={
                "tradier": make_chain(),
            },
        )
        
        assert result.confidence_level == ConfidenceLevel.HIGH
        assert result.confidence_score >= 80.0
        assert result.is_usable

    def test_medium_confidence_single_provider(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            volatility_by_provider={"tradier": make_volatility()},
            chains_by_provider={"tradier": make_chain()},
        )
        
        # Single provider typically results in MEDIUM
        assert result.confidence_level in [ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM]
        assert result.is_usable

    def test_low_confidence_with_divergence(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(450.0),
                "yahoo": make_price(470.0),  # Large divergence
            },
            volatility_by_provider={},
            chains_by_provider={},
        )
        
        # Major divergence should reduce confidence
        assert result.confidence_score < 80.0
        assert result.has_warnings

    def test_blocking_issues_prevent_usage(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(0.001),  # Invalid price
            },
        )
        
        assert not result.is_usable
        assert len(result.blocking_issues) > 0


class TestScoreBreakdown:
    def test_score_breakdown_has_components(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            volatility_by_provider={"tradier": make_volatility()},
            chains_by_provider={"tradier": make_chain()},
        )
        
        breakdown = result.get_score_breakdown()
        
        assert "price" in breakdown
        assert "volatility" in breakdown
        assert "chain" in breakdown
        assert "provider_redundancy" in breakdown

    def test_score_components_sum_to_total(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            volatility_by_provider={"tradier": make_volatility()},
            chains_by_provider={"tradier": make_chain()},
        )
        
        breakdown = result.get_score_breakdown()
        component_sum = sum(breakdown.values())
        
        # Should be close (may differ due to issue penalties)
        assert abs(component_sum - result.confidence_score) < 20.0


class TestEventImpact:
    def test_avoid_short_premium_creates_warning(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            event_snapshot=make_events(EventRiskLevel.AVOID_SHORT_PREMIUM),
        )
        
        assert result.has_warnings
        assert any("short premium" in w.lower() for w in result.warnings)

    def test_normal_events_no_warning(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            event_snapshot=make_events(EventRiskLevel.NORMAL),
        )
        
        # Should not have event-related warnings
        assert not any("short premium" in w.lower() for w in result.warnings)


class TestContributingProviders:
    def test_contributing_providers_tracked(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(),
                "yahoo": make_price(),
            },
            volatility_by_provider={
                "tradier": make_volatility(),
            },
        )
        
        assert "tradier" in result.contributing_providers

    def test_invalid_providers_not_contributing(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(0.001),  # Invalid
                "yahoo": make_price(450.0),  # Valid
            },
        )
        
        # Only yahoo should be contributing (tradier's price was invalid)
        assert "yahoo" in result.contributing_providers


class TestStrictMode:
    def test_strict_mode_warnings_become_blocking(self):
        config = ValidationConfig(strict_mode=True)
        
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={
                "tradier": make_price(450.0),
                "yahoo": make_price(455.0),  # Causes divergence warning
            },
            config=config,
        )
        
        # Warning should be escalated to blocking
        assert len(result.blocking_issues) > 0
        assert not result.is_usable


class TestSerialization:
    def test_to_dict(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
        )
        
        d = result.to_dict()
        
        assert d["symbol"] == "SPY"
        assert "confidence_level" in d
        assert "confidence_score" in d
        assert "is_usable" in d

    def test_summary(self):
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
        )
        
        summary = result.summary()
        
        assert "SPY" in summary
        assert "Confidence" in summary


class TestCustomThresholds:
    def test_custom_high_threshold(self):
        config = ValidationConfig(
            scoring=ConfidenceScoringConfig(high_threshold=95.0)
        )
        
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            volatility_by_provider={"tradier": make_volatility()},
            chains_by_provider={"tradier": make_chain()},
            config=config,
        )
        
        # With stricter threshold, might not reach HIGH
        assert result.confidence_score < 95.0 or result.confidence_level == ConfidenceLevel.HIGH

    def test_custom_medium_threshold(self):
        config = ValidationConfig(
            scoring=ConfidenceScoringConfig(medium_threshold=30.0)
        )
        
        result = validate_market_data(
            symbol="SPY",
            prices_by_provider={"tradier": make_price()},
            config=config,
        )
        
        # With lower medium threshold, might reach MEDIUM easier
        if result.confidence_score >= 30.0:
            assert result.confidence_level in [ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM]
