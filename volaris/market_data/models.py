"""
Market Data Snapshot Models

Standardized, immutable models for market data consumed by VOLARIS engines.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class EventRiskLevel(Enum):
    """Event risk classification."""
    NORMAL = "normal"
    ELEVATED = "elevated"
    AVOID_SHORT_PREMIUM = "avoid_short_premium"


class OptionType(Enum):
    """Option type."""
    CALL = "call"
    PUT = "put"


@dataclass(frozen=True)
class OHLCBar:
    """Single OHLC bar for historical data."""
    
    date: date
    """Bar date."""
    
    open: float
    """Open price."""
    
    high: float
    """High price."""
    
    low: float
    """Low price."""
    
    close: float
    """Close price."""
    
    volume: int = 0
    """Volume."""
    
    def to_dict(self) -> dict:
        return {
            "date": self.date.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


@dataclass(frozen=True)
class PriceSnapshot:
    """
    Price snapshot for an underlying symbol.
    
    Contains current spot price and historical data.
    """
    
    symbol: str
    """Underlying symbol."""
    
    spot_price: float
    """Current spot price."""
    
    timestamp: datetime
    """Snapshot timestamp."""
    
    historical_ohlc: tuple[OHLCBar, ...] = field(default_factory=tuple)
    """Historical daily OHLC bars."""
    
    atr: Optional[float] = None
    """Average True Range (14-period default)."""
    
    prev_close: Optional[float] = None
    """Previous session close."""
    
    day_high: Optional[float] = None
    """Current day high."""
    
    day_low: Optional[float] = None
    """Current day low."""
    
    @property
    def daily_change(self) -> Optional[float]:
        """Daily price change."""
        if self.prev_close and self.prev_close > 0:
            return self.spot_price - self.prev_close
        return None
    
    @property
    def daily_change_pct(self) -> Optional[float]:
        """Daily price change as percentage."""
        if self.prev_close and self.prev_close > 0:
            return (self.spot_price - self.prev_close) / self.prev_close
        return None
    
    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "spot_price": self.spot_price,
            "timestamp": self.timestamp.isoformat(),
            "atr": self.atr,
            "prev_close": self.prev_close,
            "daily_change": self.daily_change,
            "daily_change_pct": f"{self.daily_change_pct:.2%}" if self.daily_change_pct else None,
            "historical_bars": len(self.historical_ohlc),
        }


@dataclass(frozen=True)
class VolatilitySnapshot:
    """
    Volatility snapshot for an underlying symbol.
    
    Contains IV metrics and term structure.
    """
    
    symbol: str
    """Underlying symbol."""
    
    timestamp: datetime
    """Snapshot timestamp."""
    
    iv_current: float
    """Current implied volatility (annualized, decimal)."""
    
    iv_rank: float
    """IV Rank (0-1): percentile vs past year high/low."""
    
    iv_percentile: float
    """IV Percentile (0-1): % of days below current IV."""
    
    term_structure: dict[int, float] = field(default_factory=dict)
    """Term structure: DTE -> IV mapping."""
    
    hv_20: Optional[float] = None
    """20-day historical volatility."""
    
    hv_50: Optional[float] = None
    """50-day historical volatility."""
    
    @property
    def iv_hv_ratio(self) -> Optional[float]:
        """IV to HV ratio (premium indicator)."""
        if self.hv_20 and self.hv_20 > 0:
            return self.iv_current / self.hv_20
        return None
    
    @property
    def is_contango(self) -> bool:
        """Whether term structure is in contango (normal)."""
        if len(self.term_structure) < 2:
            return True
        dtes = sorted(self.term_structure.keys())
        return self.term_structure[dtes[0]] < self.term_structure[dtes[-1]]
    
    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "iv_current": f"{self.iv_current:.1%}",
            "iv_rank": f"{self.iv_rank:.1%}",
            "iv_percentile": f"{self.iv_percentile:.1%}",
            "hv_20": f"{self.hv_20:.1%}" if self.hv_20 else None,
            "iv_hv_ratio": round(self.iv_hv_ratio, 2) if self.iv_hv_ratio else None,
            "is_contango": self.is_contango,
            "term_structure": self.term_structure,
        }


@dataclass(frozen=True)
class OptionContract:
    """
    Single option contract data.
    
    Represents a point-in-time quote for an option.
    """
    
    symbol: str
    """Option symbol."""
    
    underlying: str
    """Underlying symbol."""
    
    expiration: date
    """Expiration date."""
    
    strike: float
    """Strike price."""
    
    option_type: OptionType
    """Call or put."""
    
    bid: float
    """Best bid price."""
    
    ask: float
    """Best ask price."""
    
    last: Optional[float] = None
    """Last traded price."""
    
    volume: int = 0
    """Daily volume."""
    
    open_interest: int = 0
    """Open interest."""
    
    implied_volatility: float = 0.0
    """Implied volatility (annualized, decimal)."""
    
    delta: Optional[float] = None
    """Delta."""
    
    gamma: Optional[float] = None
    """Gamma."""
    
    theta: Optional[float] = None
    """Theta."""
    
    vega: Optional[float] = None
    """Vega."""
    
    @property
    def mid(self) -> float:
        """Mid-market price."""
        return (self.bid + self.ask) / 2
    
    @property
    def spread(self) -> float:
        """Bid-ask spread."""
        return self.ask - self.bid
    
    @property
    def spread_pct(self) -> float:
        """Spread as percentage of mid."""
        if self.mid <= 0:
            return float('inf')
        return self.spread / self.mid
    
    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "underlying": self.underlying,
            "expiration": self.expiration.isoformat(),
            "strike": self.strike,
            "option_type": self.option_type.value,
            "bid": self.bid,
            "ask": self.ask,
            "mid": round(self.mid, 2),
            "volume": self.volume,
            "open_interest": self.open_interest,
            "implied_volatility": f"{self.implied_volatility:.1%}",
            "delta": self.delta,
        }


@dataclass(frozen=True)
class OptionChainSnapshot:
    """
    Option chain snapshot for a single expiration.
    
    Contains all calls and puts for a given expiration.
    """
    
    symbol: str
    """Underlying symbol."""
    
    expiration: date
    """Expiration date."""
    
    timestamp: datetime
    """Snapshot timestamp."""
    
    spot_price: float
    """Underlying spot price at snapshot time."""
    
    calls: tuple[OptionContract, ...] = field(default_factory=tuple)
    """Call options sorted by strike."""
    
    puts: tuple[OptionContract, ...] = field(default_factory=tuple)
    """Put options sorted by strike."""
    
    @property
    def days_to_expiration(self) -> int:
        """Days until expiration."""
        return (self.expiration - date.today()).days
    
    @property
    def strikes(self) -> list[float]:
        """All available strikes."""
        call_strikes = {c.strike for c in self.calls}
        put_strikes = {p.strike for p in self.puts}
        return sorted(call_strikes | put_strikes)
    
    @property
    def atm_strike(self) -> Optional[float]:
        """At-the-money strike (closest to spot)."""
        if not self.strikes:
            return None
        return min(self.strikes, key=lambda s: abs(s - self.spot_price))
    
    def get_call(self, strike: float) -> Optional[OptionContract]:
        """Get call option at specific strike."""
        for c in self.calls:
            if c.strike == strike:
                return c
        return None
    
    def get_put(self, strike: float) -> Optional[OptionContract]:
        """Get put option at specific strike."""
        for p in self.puts:
            if p.strike == strike:
                return p
        return None
    
    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "expiration": self.expiration.isoformat(),
            "timestamp": self.timestamp.isoformat(),
            "spot_price": self.spot_price,
            "days_to_expiration": self.days_to_expiration,
            "atm_strike": self.atm_strike,
            "num_calls": len(self.calls),
            "num_puts": len(self.puts),
            "strikes": self.strikes[:10],  # First 10 for brevity
        }


@dataclass(frozen=True)
class UpcomingEvent:
    """Single upcoming market event."""
    
    event_type: str
    """Event type (e.g., 'FOMC', 'CPI', 'EARNINGS')."""
    
    event_date: date
    """Event date."""
    
    description: str
    """Event description."""
    
    impact: str = "medium"
    """Expected impact: low, medium, high."""
    
    @property
    def days_until(self) -> int:
        """Days until event."""
        return (self.event_date - date.today()).days
    
    def to_dict(self) -> dict:
        return {
            "event_type": self.event_type,
            "event_date": self.event_date.isoformat(),
            "description": self.description,
            "impact": self.impact,
            "days_until": self.days_until,
        }


@dataclass(frozen=True)
class EventSnapshot:
    """
    Event risk snapshot.
    
    Contains upcoming events and derived risk classification.
    """
    
    timestamp: datetime
    """Snapshot timestamp."""
    
    upcoming_events: tuple[UpcomingEvent, ...] = field(default_factory=tuple)
    """Upcoming market events."""
    
    event_risk: EventRiskLevel = EventRiskLevel.NORMAL
    """Overall event risk classification."""
    
    notes: str = ""
    """Additional notes about event risk."""
    
    @property
    def has_high_impact_soon(self) -> bool:
        """Whether high-impact event is within 3 days."""
        for event in self.upcoming_events:
            if event.impact == "high" and event.days_until <= 3:
                return True
        return False
    
    @property
    def next_event(self) -> Optional[UpcomingEvent]:
        """Next upcoming event."""
        if not self.upcoming_events:
            return None
        return min(self.upcoming_events, key=lambda e: e.days_until)
    
    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "event_risk": self.event_risk.value,
            "num_upcoming_events": len(self.upcoming_events),
            "has_high_impact_soon": self.has_high_impact_soon,
            "next_event": self.next_event.to_dict() if self.next_event else None,
            "notes": self.notes,
        }
