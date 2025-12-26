"""
Yahoo Finance Market Data Provider

Provides free market data using Yahoo Finance.
No authentication required.

Note: Yahoo Finance is for personal use only.
Check terms of service for commercial use.
"""

import logging
from datetime import date, datetime
from typing import Optional, List

from ..models import (
    OHLCBar,
    OptionContract,
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
    OptionType,
)
from ..provider import MarketDataProvider
from ..cache import MarketDataCache


logger = logging.getLogger(__name__)


class YahooProvider(MarketDataProvider):
    """
    Yahoo Finance provider (PLACEHOLDER).
    
    This is a placeholder implementation that:
    - Defines the structure for Yahoo Finance integration
    - Does not require authentication
    - Would use yfinance library if implemented
    
    Note: yfinance is not included in dependencies.
    To enable, install yfinance and implement _fetch_* methods.
    """
    
    def __init__(self, cache: Optional[MarketDataCache] = None):
        self._cache = cache
        self._available = self._check_available()
    
    def _check_available(self) -> bool:
        """Check if yfinance is available."""
        try:
            import yfinance
            return True
        except ImportError:
            logger.info("yfinance not installed - Yahoo provider unavailable")
            return False
    
    @property
    def name(self) -> str:
        return "yahoo"
    
    @property
    def is_available(self) -> bool:
        return self._available
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """
        Get price snapshot from Yahoo Finance.
        
        PLACEHOLDER: Returns None until yfinance is installed.
        """
        if not self._available:
            return None
        
        if self._cache:
            cached = self._cache.get("price", symbol)
            if cached:
                return cached
        
        try:
            import yfinance as yf
            
            ticker = yf.Ticker(symbol)
            info = ticker.info
            history = ticker.history(period="1mo")
            
            # Build historical OHLC
            historical = []
            for idx, row in history.iterrows():
                historical.append(OHLCBar(
                    date=idx.date(),
                    open=row["Open"],
                    high=row["High"],
                    low=row["Low"],
                    close=row["Close"],
                    volume=int(row["Volume"]),
                ))
            
            # Calculate ATR
            atr = self._calculate_atr(historical)
            
            snapshot = PriceSnapshot(
                symbol=symbol.upper(),
                spot_price=info.get("regularMarketPrice", info.get("previousClose", 0)),
                timestamp=datetime.now(),
                historical_ohlc=tuple(historical),
                atr=atr,
                prev_close=info.get("previousClose"),
                day_high=info.get("dayHigh"),
                day_low=info.get("dayLow"),
            )
            
            if self._cache:
                self._cache.set("price", snapshot, symbol)
            
            return snapshot
            
        except Exception as e:
            logger.warning(f"Failed to fetch Yahoo price for {symbol}: {e}")
            return None
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """
        Get volatility snapshot from Yahoo Finance.
        
        Note: Yahoo doesn't provide IV rank/percentile directly.
        Would need historical IV data to calculate.
        """
        if not self._available:
            return None
        
        if self._cache:
            cached = self._cache.get("volatility", symbol)
            if cached:
                return cached
        
        try:
            import yfinance as yf
            
            ticker = yf.Ticker(symbol)
            
            # Get current IV from options (approximate)
            try:
                expirations = ticker.options
                if expirations:
                    chain = ticker.option_chain(expirations[0])
                    # Average IV from ATM options
                    atm_calls = chain.calls[chain.calls["inTheMoney"] == False].head(5)
                    avg_iv = atm_calls["impliedVolatility"].mean() if not atm_calls.empty else 0.25
                else:
                    avg_iv = 0.25
            except:
                avg_iv = 0.25
            
            snapshot = VolatilitySnapshot(
                symbol=symbol.upper(),
                timestamp=datetime.now(),
                iv_current=avg_iv,
                iv_rank=0.5,  # Would need historical data
                iv_percentile=0.5,  # Would need historical data
                term_structure={},  # Would need to parse all expirations
            )
            
            if self._cache:
                self._cache.set("volatility", snapshot, symbol)
            
            return snapshot
            
        except Exception as e:
            logger.warning(f"Failed to fetch Yahoo volatility for {symbol}: {e}")
            return None
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """Get option chain from Yahoo Finance."""
        if not self._available:
            return None
        
        cache_key = f"{symbol}_{expiration.isoformat()}"
        
        if self._cache:
            cached = self._cache.get("chain", cache_key)
            if cached:
                return cached
        
        try:
            import yfinance as yf
            
            ticker = yf.Ticker(symbol)
            chain = ticker.option_chain(expiration.isoformat())
            
            spot = ticker.info.get("regularMarketPrice", 100)
            
            calls = []
            for _, row in chain.calls.iterrows():
                calls.append(self._parse_yahoo_option(row, symbol, expiration, OptionType.CALL))
            
            puts = []
            for _, row in chain.puts.iterrows():
                puts.append(self._parse_yahoo_option(row, symbol, expiration, OptionType.PUT))
            
            snapshot = OptionChainSnapshot(
                symbol=symbol.upper(),
                expiration=expiration,
                timestamp=datetime.now(),
                spot_price=spot,
                calls=tuple(calls),
                puts=tuple(puts),
            )
            
            if self._cache:
                self._cache.set("chain", snapshot, cache_key)
            
            return snapshot
            
        except Exception as e:
            logger.warning(f"Failed to fetch Yahoo chain for {symbol}: {e}")
            return None
    
    def get_expirations(self, symbol: str) -> List[date]:
        """Get available expirations from Yahoo Finance."""
        if not self._available:
            return []
        
        try:
            import yfinance as yf
            
            ticker = yf.Ticker(symbol)
            expirations = ticker.options
            
            return [date.fromisoformat(exp) for exp in expirations]
            
        except Exception as e:
            logger.warning(f"Failed to fetch Yahoo expirations for {symbol}: {e}")
            return []
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """
        Yahoo Finance doesn't provide economic calendar.
        Returns None.
        """
        return None
    
    def _parse_yahoo_option(
        self,
        row,
        symbol: str,
        expiration: date,
        option_type: OptionType,
    ) -> OptionContract:
        """Parse Yahoo option chain row into OptionContract."""
        return OptionContract(
            symbol=row.get("contractSymbol", ""),
            underlying=symbol.upper(),
            expiration=expiration,
            strike=row.get("strike", 0),
            option_type=option_type,
            bid=row.get("bid", 0),
            ask=row.get("ask", 0),
            last=row.get("lastPrice"),
            volume=int(row.get("volume", 0) or 0),
            open_interest=int(row.get("openInterest", 0) or 0),
            implied_volatility=row.get("impliedVolatility", 0),
            delta=None,  # Yahoo doesn't provide Greeks
            gamma=None,
            theta=None,
            vega=None,
        )
    
    def _calculate_atr(self, bars: List[OHLCBar], period: int = 14) -> float:
        """Calculate ATR from OHLC bars."""
        if len(bars) < 2:
            return 0.0
        
        true_ranges = []
        for i in range(1, min(len(bars), period + 1)):
            high = bars[i].high
            low = bars[i].low
            prev_close = bars[i - 1].close
            
            tr = max(
                high - low,
                abs(high - prev_close),
                abs(low - prev_close),
            )
            true_ranges.append(tr)
        
        return sum(true_ranges) / len(true_ranges) if true_ranges else 0.0
