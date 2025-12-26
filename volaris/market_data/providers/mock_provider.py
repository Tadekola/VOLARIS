"""
Mock Market Data Provider

Provides deterministic fake data for testing and examples.
No external dependencies or API calls.
"""

import math
from datetime import date, datetime, timedelta
from typing import Optional, List

from ..models import (
    OHLCBar,
    OptionContract,
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    UpcomingEvent,
    EventSnapshot,
    EventRiskLevel,
    OptionType,
)
from ..provider import MarketDataProvider
from ..cache import MarketDataCache


class MockProvider(MarketDataProvider):
    """
    Mock provider with deterministic fake data.
    
    Used for testing and examples. Generates realistic-looking
    but completely synthetic market data.
    """
    
    # Default mock prices for common symbols
    MOCK_PRICES = {
        "SPY": 450.0,
        "QQQ": 380.0,
        "IWM": 200.0,
        "AAPL": 175.0,
        "MSFT": 375.0,
        "NVDA": 480.0,
        "TSLA": 250.0,
    }
    
    # Default mock IV levels
    MOCK_IV = {
        "SPY": 0.18,
        "QQQ": 0.22,
        "IWM": 0.24,
        "AAPL": 0.28,
        "MSFT": 0.25,
        "NVDA": 0.45,
        "TSLA": 0.55,
    }
    
    def __init__(self, cache: Optional[MarketDataCache] = None):
        self._cache = cache
        self._available = True
    
    @property
    def name(self) -> str:
        return "mock"
    
    @property
    def is_available(self) -> bool:
        return self._available
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """Generate mock price snapshot."""
        # Check cache first
        if self._cache:
            cached = self._cache.get("price", symbol)
            if cached:
                return cached
        
        spot = self.MOCK_PRICES.get(symbol.upper(), 100.0)
        
        # Generate mock historical data (20 bars)
        historical = self._generate_historical_ohlc(symbol, spot, 20)
        
        # Calculate ATR from historical
        atr = self._calculate_atr(historical)
        
        snapshot = PriceSnapshot(
            symbol=symbol.upper(),
            spot_price=spot,
            timestamp=datetime.now(),
            historical_ohlc=tuple(historical),
            atr=atr,
            prev_close=spot * 0.998,  # Slight up day
            day_high=spot * 1.005,
            day_low=spot * 0.995,
        )
        
        # Cache result
        if self._cache:
            self._cache.set("price", snapshot, symbol)
        
        return snapshot
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """Generate mock volatility snapshot."""
        if self._cache:
            cached = self._cache.get("volatility", symbol)
            if cached:
                return cached
        
        base_iv = self.MOCK_IV.get(symbol.upper(), 0.25)
        
        # Generate term structure (slight contango)
        term_structure = {
            7: base_iv * 1.05,
            14: base_iv * 1.02,
            21: base_iv * 1.00,
            30: base_iv * 0.98,
            45: base_iv * 0.96,
            60: base_iv * 0.95,
        }
        
        snapshot = VolatilitySnapshot(
            symbol=symbol.upper(),
            timestamp=datetime.now(),
            iv_current=base_iv,
            iv_rank=0.55,  # Mid-range IV
            iv_percentile=0.60,
            term_structure=term_structure,
            hv_20=base_iv * 0.85,
            hv_50=base_iv * 0.80,
        )
        
        if self._cache:
            self._cache.set("volatility", snapshot, symbol)
        
        return snapshot
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """Generate mock option chain."""
        cache_key = f"{symbol}_{expiration.isoformat()}"
        
        if self._cache:
            cached = self._cache.get("chain", cache_key)
            if cached:
                return cached
        
        spot = self.MOCK_PRICES.get(symbol.upper(), 100.0)
        iv = self.MOCK_IV.get(symbol.upper(), 0.25)
        dte = (expiration - date.today()).days
        
        # Generate strikes around spot
        strike_range = int(spot * 0.10)  # 10% range
        strike_step = self._get_strike_step(spot)
        
        base_strike = round(spot / strike_step) * strike_step
        strikes = [
            base_strike + i * strike_step
            for i in range(-10, 11)
        ]
        
        calls = []
        puts = []
        
        for strike in strikes:
            call = self._generate_option_contract(
                symbol, expiration, strike, OptionType.CALL, spot, iv, dte
            )
            put = self._generate_option_contract(
                symbol, expiration, strike, OptionType.PUT, spot, iv, dte
            )
            calls.append(call)
            puts.append(put)
        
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
    
    def get_expirations(self, symbol: str) -> List[date]:
        """Generate mock expiration dates."""
        today = date.today()
        expirations = []
        
        # Weekly expirations for 8 weeks
        for i in range(1, 9):
            exp = today + timedelta(days=i * 7)
            # Adjust to Friday
            days_until_friday = (4 - exp.weekday()) % 7
            exp = exp + timedelta(days=days_until_friday)
            expirations.append(exp)
        
        # Monthly expirations for next 3 months
        for i in range(1, 4):
            # Third Friday of month
            month = today.month + i
            year = today.year
            if month > 12:
                month -= 12
                year += 1
            
            first_of_month = date(year, month, 1)
            first_friday = first_of_month + timedelta(days=(4 - first_of_month.weekday()) % 7)
            third_friday = first_friday + timedelta(days=14)
            expirations.append(third_friday)
        
        return sorted(set(expirations))
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """Generate mock event snapshot."""
        if self._cache:
            cached = self._cache.get("event", "global")
            if cached:
                return cached
        
        today = date.today()
        
        # Generate some mock upcoming events
        events = [
            UpcomingEvent(
                event_type="FOMC",
                event_date=today + timedelta(days=15),
                description="Federal Reserve Meeting",
                impact="high",
            ),
            UpcomingEvent(
                event_type="CPI",
                event_date=today + timedelta(days=8),
                description="Consumer Price Index Release",
                impact="high",
            ),
            UpcomingEvent(
                event_type="JOBS",
                event_date=today + timedelta(days=22),
                description="Non-Farm Payrolls",
                impact="medium",
            ),
        ]
        
        # Determine risk level based on proximity of high-impact events
        risk = EventRiskLevel.NORMAL
        for event in events:
            if event.impact == "high" and event.days_until <= 2:
                risk = EventRiskLevel.AVOID_SHORT_PREMIUM
                break
            elif event.impact == "high" and event.days_until <= 5:
                risk = EventRiskLevel.ELEVATED
        
        snapshot = EventSnapshot(
            timestamp=datetime.now(),
            upcoming_events=tuple(events),
            event_risk=risk,
            notes="Mock event data for testing",
        )
        
        if self._cache:
            self._cache.set("event", snapshot, "global")
        
        return snapshot
    
    def _generate_historical_ohlc(
        self,
        symbol: str,
        current_price: float,
        num_bars: int,
    ) -> List[OHLCBar]:
        """Generate mock historical OHLC data."""
        bars = []
        price = current_price
        
        for i in range(num_bars, 0, -1):
            bar_date = date.today() - timedelta(days=i)
            
            # Random-ish daily movement based on symbol hash
            seed = hash(f"{symbol}_{bar_date}") % 1000
            change_pct = (seed - 500) / 10000  # -5% to +5%
            
            open_price = price
            close_price = price * (1 + change_pct)
            high_price = max(open_price, close_price) * 1.005
            low_price = min(open_price, close_price) * 0.995
            
            bars.append(OHLCBar(
                date=bar_date,
                open=round(open_price, 2),
                high=round(high_price, 2),
                low=round(low_price, 2),
                close=round(close_price, 2),
                volume=1000000 + (seed * 1000),
            ))
            
            price = close_price
        
        return bars
    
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
    
    def _get_strike_step(self, spot: float) -> float:
        """Determine appropriate strike step for a given spot price."""
        if spot < 50:
            return 1.0
        elif spot < 200:
            return 2.5
        elif spot < 500:
            return 5.0
        else:
            return 10.0
    
    def _generate_option_contract(
        self,
        symbol: str,
        expiration: date,
        strike: float,
        option_type: OptionType,
        spot: float,
        iv: float,
        dte: int,
    ) -> OptionContract:
        """Generate a mock option contract with realistic pricing."""
        # Simple Black-Scholes approximation
        moneyness = (spot - strike) / spot if option_type == OptionType.CALL else (strike - spot) / spot
        
        # Intrinsic value
        if option_type == OptionType.CALL:
            intrinsic = max(0, spot - strike)
        else:
            intrinsic = max(0, strike - spot)
        
        # Time value (simplified)
        time_factor = math.sqrt(dte / 365)
        extrinsic = spot * iv * time_factor * 0.4  # Simplified
        
        # Adjust extrinsic for moneyness
        if abs(moneyness) > 0.05:
            extrinsic *= max(0.1, 1 - abs(moneyness) * 5)
        
        mid = intrinsic + extrinsic
        mid = max(0.01, mid)
        
        spread = mid * 0.02  # 2% spread
        bid = max(0.01, mid - spread / 2)
        ask = mid + spread / 2
        
        # Calculate delta (simplified)
        if option_type == OptionType.CALL:
            delta = 0.5 + moneyness * 2
            delta = max(0.01, min(0.99, delta))
        else:
            delta = -0.5 + moneyness * 2
            delta = max(-0.99, min(-0.01, delta))
        
        return OptionContract(
            symbol=f"{symbol}{expiration.strftime('%y%m%d')}{option_type.value[0].upper()}{int(strike*1000):08d}",
            underlying=symbol.upper(),
            expiration=expiration,
            strike=strike,
            option_type=option_type,
            bid=round(bid, 2),
            ask=round(ask, 2),
            last=round(mid, 2),
            volume=int(1000 / (1 + abs(moneyness) * 10)),
            open_interest=int(5000 / (1 + abs(moneyness) * 5)),
            implied_volatility=iv,
            delta=round(delta, 3),
            gamma=round(0.01 / (1 + abs(moneyness) * 3), 4),
            theta=round(-mid * 0.02 / max(1, dte), 4),
            vega=round(spot * time_factor * 0.01, 4),
        )
