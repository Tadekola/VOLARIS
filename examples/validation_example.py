"""
Market Data Validation Example

Demonstrates the validation layer with conflicting provider data.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from datetime import datetime, date, timedelta

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    OptionContract,
    OptionType,
    EventSnapshot,
    EventRiskLevel,
)
from volaris.market_data_validation import (
    validate_market_data,
    ValidationConfig,
    ConfidenceLevel,
)


def make_price(price: float, provider: str) -> PriceSnapshot:
    """Create a price snapshot."""
    return PriceSnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        spot_price=price,
        prev_close=price - 1,
        day_high=price + 2,
        day_low=price - 2,
        historical_ohlc=(),
    )


def make_volatility(iv: float, iv_rank: float) -> VolatilitySnapshot:
    """Create a volatility snapshot."""
    return VolatilitySnapshot(
        symbol="SPY",
        timestamp=datetime.now(),
        iv_current=iv,
        iv_rank=iv_rank,
        iv_percentile=iv_rank + 0.05,
        hv_20=iv - 0.02,
        term_structure={30: iv, 60: iv - 0.01},
    )


def make_chain(num_strikes: int = 15) -> OptionChainSnapshot:
    """Create an option chain snapshot."""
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


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Market Data Validation -- Examples")
    print("=" * 70)
    
    # Example 1: Perfect agreement - HIGH confidence
    print_separator()
    print("EXAMPLE 1: Perfect Provider Agreement")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
            "yahoo": make_price(450.05, "yahoo"),
        },
        volatility_by_provider={
            "tradier": make_volatility(0.18, 0.55),
            "yahoo": make_volatility(0.175, 0.53),
        },
        chains_by_provider={
            "tradier": make_chain(20),
        },
    )
    
    print(result.summary())
    print(f"\nScore breakdown: {result.get_score_breakdown()}")
    
    # Example 2: Price divergence - MEDIUM confidence
    print_separator()
    print("EXAMPLE 2: Price Divergence Between Providers")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
            "yahoo": make_price(455.00, "yahoo"),  # 1.1% divergence
        },
        volatility_by_provider={
            "tradier": make_volatility(0.18, 0.55),
        },
        chains_by_provider={
            "tradier": make_chain(15),
        },
    )
    
    print(result.summary())
    print(f"\nPrice divergence: {result.price_validation.max_divergence_pct:.3f}%")
    print(f"Prices by provider: {result.price_validation.price_by_provider}")
    
    # Example 3: Single provider - slightly reduced confidence
    print_separator()
    print("EXAMPLE 3: Single Provider Only")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
        },
        volatility_by_provider={
            "tradier": make_volatility(0.18, 0.55),
        },
        chains_by_provider={
            "tradier": make_chain(15),
        },
    )
    
    print(result.summary())
    print(f"\nProvider redundancy reduced score slightly")
    
    # Example 4: Invalid price from one provider - fallback
    print_separator()
    print("EXAMPLE 4: Invalid Price with Fallback")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(0.001, "tradier"),  # Invalid - too low
            "yahoo": make_price(450.00, "yahoo"),  # Valid
        },
        volatility_by_provider={
            "yahoo": make_volatility(0.18, 0.55),
        },
    )
    
    print(result.summary())
    print(f"\nSelected provider: {result.price_validation.selected_provider}")
    print(f"(Tradier's invalid price was rejected)")
    
    # Example 5: Event risk warning
    print_separator()
    print("EXAMPLE 5: High-Impact Event Warning")
    print("-" * 50)
    
    event = EventSnapshot(
        timestamp=datetime.now(),
        event_risk=EventRiskLevel.AVOID_SHORT_PREMIUM,
        upcoming_events=[],
        notes="FOMC meeting tomorrow",
    )
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
        },
        event_snapshot=event,
    )
    
    print(result.summary())
    print("\nEvent warning propagated - short premium strategies flagged")
    
    # Example 6: Blocking issue - unusable data
    print_separator()
    print("EXAMPLE 6: Blocking Issue (Unusable Data)")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(0.001, "tradier"),  # Invalid
            "yahoo": make_price(-10.0, "yahoo"),  # Also invalid
        },
    )
    
    print(result.summary())
    print(f"\nIs usable: {result.is_usable}")
    print("No valid price data available - snapshot blocked")
    
    # Example 7: IV out of bounds
    print_separator()
    print("EXAMPLE 7: IV Validation")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
        },
        volatility_by_provider={
            "tradier": make_volatility(3.5, 0.55),  # 350% IV - too high
        },
    )
    
    print(result.summary())
    print("\nExtreme IV was flagged as invalid")
    
    # Example 8: Chain with issues
    print_separator()
    print("EXAMPLE 8: Chain Validation Issues")
    print("-" * 50)
    
    # Create chain with bid > ask (invalid)
    bad_chain = make_chain(15)
    # Manually corrupt the chain
    for call in bad_chain.calls[:5]:
        call.bid, call.ask = call.ask, call.bid  # Invert bid/ask
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
        },
        chains_by_provider={
            "tradier": bad_chain,
        },
    )
    
    print(result.summary())
    if result.chain_validation:
        print(f"\nBid/Ask valid: {result.chain_validation.bid_ask_valid}")
    
    # Example 9: Complete validation summary
    print_separator()
    print("EXAMPLE 9: Full Validation with All Components")
    print("-" * 50)
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={
            "tradier": make_price(450.00, "tradier"),
            "yahoo": make_price(450.10, "yahoo"),
        },
        volatility_by_provider={
            "tradier": make_volatility(0.18, 0.55),
            "yahoo": make_volatility(0.175, 0.52),
        },
        chains_by_provider={
            "tradier": make_chain(20),
            "yahoo": make_chain(18),
        },
        event_snapshot=EventSnapshot(
            timestamp=datetime.now(),
            event_risk=EventRiskLevel.NORMAL,
            upcoming_events=[],
            notes="No major events",
        ),
    )
    
    print(result.summary())
    print(f"\nDetailed breakdown:")
    print(f"  Price score: {result.price_validation.score_contribution:.1f}/35")
    print(f"  Volatility score: {result.volatility_validation.score_contribution:.1f}/25")
    print(f"  Chain score: {result.chain_validation.score_contribution:.1f}/30")
    print(f"  Total: {result.confidence_score:.1f}/100")
    
    # Example 10: JSON serialization
    print_separator()
    print("EXAMPLE 10: JSON Serialization")
    print("-" * 50)
    
    import json
    
    result = validate_market_data(
        symbol="SPY",
        prices_by_provider={"tradier": make_price(450.00, "tradier")},
    )
    
    print(json.dumps(result.to_dict(), indent=2, default=str))
    
    print_separator()
    print("Examples complete.")
    print("\nKEY PRINCIPLE: VOLARIS engines must ONLY consume")
    print("ValidatedMarketSnapshot objects, never raw provider data.")


if __name__ == "__main__":
    main()
