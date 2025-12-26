"""
Market Data Layer Example

Demonstrates how to use the market data layer to pull
standardized snapshots from various providers.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from datetime import date, timedelta
import json

from volaris.market_data import (
    get_provider,
    MarketDataConfig,
    MarketDataCache,
)
from volaris.market_data.router import ProviderType, get_mock_provider


def print_separator():
    print("\n" + "=" * 70 + "\n")


def main():
    print("=" * 70)
    print("VOLARIS Market Data Layer -- Examples")
    print("=" * 70)
    
    # Example 1: Get Mock Provider
    print_separator()
    print("EXAMPLE 1: Basic Provider Usage")
    print("          Using MockProvider for demo data")
    print("-" * 50)
    
    provider = get_mock_provider()
    
    print(f"\nProvider: {provider.name}")
    print(f"Available: {provider.is_available}")
    
    health = provider.health_check()
    print(f"Health: {health}")
    
    # Example 2: Price Snapshot
    print_separator()
    print("EXAMPLE 2: Price Snapshot")
    print("-" * 50)
    
    price = provider.get_price_snapshot("SPY")
    
    print(f"\nSymbol: {price.symbol}")
    print(f"Spot Price: ${price.spot_price:.2f}")
    print(f"Prev Close: ${price.prev_close:.2f}")
    print(f"Day High: ${price.day_high:.2f}")
    print(f"Day Low: ${price.day_low:.2f}")
    print(f"ATR (14): ${price.atr:.2f}")
    print(f"Daily Change: {price.daily_change_pct:.2%}" if price.daily_change_pct else "N/A")
    print(f"Historical Bars: {len(price.historical_ohlc)}")
    
    # Example 3: Volatility Snapshot
    print_separator()
    print("EXAMPLE 3: Volatility Snapshot")
    print("-" * 50)
    
    vol = provider.get_volatility_snapshot("SPY")
    
    print(f"\nSymbol: {vol.symbol}")
    print(f"Current IV: {vol.iv_current:.1%}")
    print(f"IV Rank: {vol.iv_rank:.1%}")
    print(f"IV Percentile: {vol.iv_percentile:.1%}")
    print(f"HV (20-day): {vol.hv_20:.1%}" if vol.hv_20 else "N/A")
    print(f"IV/HV Ratio: {vol.iv_hv_ratio:.2f}" if vol.iv_hv_ratio else "N/A")
    print(f"Term Structure (Contango): {vol.is_contango}")
    
    print("\nTerm Structure:")
    for dte, iv in sorted(vol.term_structure.items()):
        print(f"  {dte} DTE: {iv:.1%}")
    
    # Example 4: Option Chain
    print_separator()
    print("EXAMPLE 4: Option Chain Snapshot")
    print("-" * 50)
    
    expiration = date.today() + timedelta(days=45)
    chain = provider.get_option_chain("SPY", expiration)
    
    print(f"\nSymbol: {chain.symbol}")
    print(f"Expiration: {chain.expiration} ({chain.days_to_expiration} DTE)")
    print(f"Spot Price: ${chain.spot_price:.2f}")
    print(f"ATM Strike: ${chain.atm_strike:.2f}")
    print(f"Num Calls: {len(chain.calls)}")
    print(f"Num Puts: {len(chain.puts)}")
    print(f"Available Strikes: {len(chain.strikes)}")
    
    # Show ATM options
    atm_call = chain.get_call(chain.atm_strike)
    atm_put = chain.get_put(chain.atm_strike)
    
    if atm_call:
        print(f"\nATM Call ({atm_call.strike}):")
        print(f"  Bid/Ask: ${atm_call.bid:.2f} / ${atm_call.ask:.2f}")
        print(f"  Mid: ${atm_call.mid:.2f}")
        print(f"  IV: {atm_call.implied_volatility:.1%}")
        print(f"  Delta: {atm_call.delta:.3f}")
        print(f"  Theta: ${atm_call.theta:.4f}")
    
    if atm_put:
        print(f"\nATM Put ({atm_put.strike}):")
        print(f"  Bid/Ask: ${atm_put.bid:.2f} / ${atm_put.ask:.2f}")
        print(f"  Mid: ${atm_put.mid:.2f}")
        print(f"  IV: {atm_put.implied_volatility:.1%}")
        print(f"  Delta: {atm_put.delta:.3f}")
    
    # Example 5: Available Expirations
    print_separator()
    print("EXAMPLE 5: Available Expirations")
    print("-" * 50)
    
    expirations = provider.get_expirations("SPY")
    
    print(f"\nAvailable Expirations for SPY: {len(expirations)}")
    for exp in expirations[:5]:
        dte = (exp - date.today()).days
        print(f"  {exp} ({dte} DTE)")
    if len(expirations) > 5:
        print(f"  ... and {len(expirations) - 5} more")
    
    # Example 6: Event Snapshot
    print_separator()
    print("EXAMPLE 6: Event Snapshot")
    print("-" * 50)
    
    events = provider.get_event_snapshot()
    
    print(f"\nEvent Risk Level: {events.event_risk.value.upper()}")
    print(f"Has High-Impact Soon: {events.has_high_impact_soon}")
    print(f"Notes: {events.notes}")
    
    print("\nUpcoming Events:")
    for event in events.upcoming_events:
        print(f"  [{event.impact.upper()}] {event.event_type}: {event.description}")
        print(f"         Date: {event.event_date} ({event.days_until} days)")
    
    # Example 7: Multiple Symbols
    print_separator()
    print("EXAMPLE 7: Multiple Symbols")
    print("-" * 50)
    
    symbols = ["SPY", "QQQ", "IWM", "AAPL", "NVDA"]
    
    print("\nPrice Summary:")
    print(f"  {'Symbol':<8} {'Price':>10} {'IV':>8} {'IV Rank':>10}")
    print(f"  {'-'*8} {'-'*10} {'-'*8} {'-'*10}")
    
    for symbol in symbols:
        price = provider.get_price_snapshot(symbol)
        vol = provider.get_volatility_snapshot(symbol)
        
        print(f"  {symbol:<8} ${price.spot_price:>8.2f} {vol.iv_current:>7.1%} {vol.iv_rank:>9.1%}")
    
    # Example 8: Caching
    print_separator()
    print("EXAMPLE 8: Cache Statistics")
    print("-" * 50)
    
    cache = MarketDataCache()
    cached_provider = get_provider(
        MarketDataConfig(provider=ProviderType.MOCK),
        cache=cache,
    )
    
    # Make some requests
    for _ in range(3):
        cached_provider.get_price_snapshot("SPY")
        cached_provider.get_volatility_snapshot("SPY")
    
    print(f"\nCache Stats:")
    for key, value in cache.stats.items():
        print(f"  {key}: {value}")
    
    # Example 9: Provider Configuration
    print_separator()
    print("EXAMPLE 9: Provider Configuration")
    print("-" * 50)
    
    print("\nAvailable Providers:")
    print("  - mock: Deterministic fake data (default)")
    print("  - csv: Read from local CSV/JSON files")
    print("  - tradier: Tradier API (requires TRADIER_API_KEY)")
    print("  - yahoo: Yahoo Finance (requires yfinance)")
    
    print("\nConfiguration via environment:")
    print("  MARKET_DATA_PROVIDER=mock|csv|tradier|yahoo")
    print("  MARKET_DATA_CACHE=true|false")
    print("  MARKET_DATA_CSV_PATH=/path/to/data")
    print("  TRADIER_API_KEY=<key>  # Never hardcode!")
    print("  TRADIER_ACCOUNT_ID=<id>")
    
    # Example 10: JSON Serialization
    print_separator()
    print("EXAMPLE 10: JSON Serialization")
    print("-" * 50)
    
    print("\nPrice Snapshot as JSON:")
    print(json.dumps(price.to_dict(), indent=2, default=str)[:400] + "...")
    
    print("\nVolatility Snapshot as JSON:")
    print(json.dumps(vol.to_dict(), indent=2, default=str))
    
    print_separator()
    print("Examples complete.")
    print("\nNOTE: This is a READ-ONLY market data layer.")
    print("No trades are executed. Data is provided for VOLARIS decision engines.")


if __name__ == "__main__":
    main()
