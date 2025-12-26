"""
Unit Tests for Option Chain Validation

Tests cover chain integrity, bid/ask validation, and reconciliation.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import pytest
from datetime import datetime, date, timedelta

from volaris.market_data.models import (
    OptionChainSnapshot,
    OptionContract,
    OptionType,
)
from volaris.market_data_validation import (
    ValidationConfig,
    IssueSeverity,
)
from volaris.market_data_validation.validator import validate_chain
from volaris.market_data_validation.reconciler import reconcile_chains
from volaris.market_data_validation.config import ChainValidationConfig


def make_option_contract(
    strike: float,
    option_type: OptionType,
    bid: float = 1.0,
    ask: float = 1.10,
    expiration: date = None,
) -> OptionContract:
    """Helper to create option contract."""
    if expiration is None:
        expiration = date.today() + timedelta(days=45)
    
    return OptionContract(
        symbol=f"SPY{expiration.strftime('%y%m%d')}{option_type.value[0]}{int(strike*1000):08d}",
        underlying="SPY",
        expiration=expiration,
        strike=strike,
        option_type=option_type,
        bid=bid,
        ask=ask,
        last=(bid + ask) / 2,
        volume=100,
        open_interest=1000,
        implied_volatility=0.20,
        delta=0.5 if option_type == OptionType.CALL else -0.5,
        gamma=0.05,
        theta=-0.02,
        vega=0.10,
    )


def make_chain_snapshot(
    num_strikes: int = 10,
    expiration: date = None,
    valid_bid_ask: bool = True,
) -> OptionChainSnapshot:
    """Helper to create chain snapshot."""
    if expiration is None:
        expiration = date.today() + timedelta(days=45)
    
    base_strike = 440
    calls = []
    puts = []
    
    for i in range(num_strikes):
        strike = base_strike + i * 5
        bid = max(0.10, 10.0 - i * 0.5)
        ask = bid + 0.10 if valid_bid_ask else bid - 0.10  # Invalid if not valid_bid_ask
        
        calls.append(make_option_contract(strike, OptionType.CALL, bid, ask, expiration))
        puts.append(make_option_contract(strike, OptionType.PUT, bid, ask, expiration))
    
    return OptionChainSnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        expiration=expiration,
        spot_price=450.0,
        calls=calls,
        puts=puts,
    )


class TestSingleChainValidation:
    def test_valid_chain(self):
        chain = make_chain_snapshot(num_strikes=10)
        result = validate_chain(chain, "tradier")
        
        assert result.is_valid
        assert result.strikes_monotonic
        assert result.bid_ask_valid
        assert result.num_strikes == 10

    def test_missing_chain(self):
        result = validate_chain(None, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "CHAIN_MISSING" for i in result.issues)

    def test_insufficient_strikes(self):
        chain = make_chain_snapshot(num_strikes=3)
        result = validate_chain(chain, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "INSUFFICIENT_STRIKES" for i in result.issues)

    def test_bid_ask_inverted(self):
        chain = make_chain_snapshot(valid_bid_ask=False)
        result = validate_chain(chain, "tradier")
        
        # Still valid but with warning
        assert result.is_valid
        assert not result.bid_ask_valid
        assert any(i.code == "BID_ASK_INVERTED" for i in result.issues)

    def test_dte_too_low(self):
        chain = make_chain_snapshot(expiration=date.today())
        result = validate_chain(chain, "tradier")
        
        assert result.is_valid  # Warning, not blocking
        assert not result.expirations_valid
        assert any(i.code == "DTE_TOO_LOW" for i in result.issues)

    def test_dte_too_high(self):
        chain = make_chain_snapshot(expiration=date.today() + timedelta(days=400))
        result = validate_chain(chain, "tradier")
        
        assert result.is_valid  # Warning, not blocking
        assert not result.expirations_valid
        assert any(i.code == "DTE_TOO_HIGH" for i in result.issues)


class TestChainReconciliation:
    def test_single_provider(self):
        chains = {"tradier": make_chain_snapshot()}
        result, selected = reconcile_chains(chains)
        
        assert result.is_valid
        assert result.selected_provider == "tradier"
        assert selected is not None

    def test_provider_priority(self):
        chains = {
            "yahoo": make_chain_snapshot(),
            "tradier": make_chain_snapshot(),
        }
        result, selected = reconcile_chains(chains)
        
        # Tradier has priority
        assert result.selected_provider == "tradier"

    def test_fallback_on_invalid(self):
        chains = {
            "tradier": make_chain_snapshot(num_strikes=2),  # Invalid
            "yahoo": make_chain_snapshot(num_strikes=15),  # Valid
        }
        result, selected = reconcile_chains(chains)
        
        assert result.is_valid
        assert result.selected_provider == "yahoo"

    def test_no_valid_chains(self):
        chains = {
            "tradier": make_chain_snapshot(num_strikes=2),
            "yahoo": make_chain_snapshot(num_strikes=3),
        }
        result, selected = reconcile_chains(chains)
        
        assert not result.is_valid
        assert selected is None
        assert any(i.code == "NO_VALID_CHAINS" for i in result.issues)


class TestChainScoring:
    def test_full_score_valid_chain(self):
        chains = {"tradier": make_chain_snapshot(num_strikes=20)}
        result, _ = reconcile_chains(chains)
        
        # Should get close to full 30 points
        assert result.score_contribution >= 25.0

    def test_reduced_score_bid_ask_issues(self):
        chains = {"tradier": make_chain_snapshot(valid_bid_ask=False)}
        result, _ = reconcile_chains(chains)
        
        # Score reduced for bid/ask issues
        assert result.score_contribution < 30.0

    def test_reduced_score_low_strikes(self):
        chains = {"tradier": make_chain_snapshot(num_strikes=7)}
        result, _ = reconcile_chains(chains)
        
        # Score reduced for low strike count
        assert result.score_contribution < 30.0


class TestMissingSides:
    def test_missing_puts(self):
        chain = make_chain_snapshot()
        # Remove puts
        chain = OptionChainSnapshot(
            symbol=chain.symbol,
            timestamp=chain.timestamp,
            expiration=chain.expiration,
            spot_price=chain.spot_price,
            calls=chain.calls,
            puts=[],  # No puts
        )
        
        result = validate_chain(chain, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "MISSING_OPTION_SIDE" for i in result.issues)

    def test_missing_calls(self):
        chain = make_chain_snapshot()
        chain = OptionChainSnapshot(
            symbol=chain.symbol,
            timestamp=chain.timestamp,
            expiration=chain.expiration,
            spot_price=chain.spot_price,
            calls=[],  # No calls
            puts=chain.puts,
        )
        
        result = validate_chain(chain, "tradier")
        
        assert not result.is_valid
        assert any(i.code == "MISSING_OPTION_SIDE" for i in result.issues)


class TestCustomConfig:
    def test_custom_min_strikes(self):
        config = ValidationConfig(
            chain=ChainValidationConfig(min_strikes=3)
        )
        
        chain = make_chain_snapshot(num_strikes=4)
        result = validate_chain(chain, "tradier", config)
        
        assert result.is_valid

    def test_no_require_both_sides(self):
        config = ValidationConfig(
            chain=ChainValidationConfig(require_both_sides=False)
        )
        
        chain = make_chain_snapshot()
        chain = OptionChainSnapshot(
            symbol=chain.symbol,
            timestamp=chain.timestamp,
            expiration=chain.expiration,
            spot_price=chain.spot_price,
            calls=chain.calls,
            puts=[],  # No puts
        )
        
        result = validate_chain(chain, "tradier", config)
        
        # Should be valid without puts when not required
        assert result.is_valid
