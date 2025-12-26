"""
Input Data Models for Regime Detection Engine

These models represent the data structures assumed to be provided
by upstream data ingestion systems. This module does NOT implement
data fetching — it only defines the contracts.
"""

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Optional


class MacroEventType(Enum):
    """Known macro events that impact options pricing and risk."""
    
    FOMC = "fomc"                    # Federal Reserve interest rate decision
    CPI = "cpi"                      # Consumer Price Index release
    NFP = "nfp"                      # Non-Farm Payrolls
    PPI = "ppi"                      # Producer Price Index
    GDP = "gdp"                      # GDP release
    PCE = "pce"                      # Personal Consumption Expenditures
    RETAIL_SALES = "retail_sales"
    JOBLESS_CLAIMS = "jobless_claims"
    ISM_MANUFACTURING = "ism_manufacturing"
    ISM_SERVICES = "ism_services"


@dataclass(frozen=True)
class OHLCBar:
    """Single OHLC price bar."""
    
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: Optional[int] = None
    
    def __post_init__(self) -> None:
        if self.high < self.low:
            raise ValueError("High must be >= Low")
        if self.high < self.open or self.high < self.close:
            raise ValueError("High must be >= Open and Close")
        if self.low > self.open or self.low > self.close:
            raise ValueError("Low must be <= Open and Close")


@dataclass(frozen=True)
class PriceHistory:
    """
    Daily OHLC price history for an underlying.
    
    Bars should be sorted in ascending date order (oldest first).
    Minimum 200 bars required for full regime detection.
    """
    
    symbol: str
    bars: tuple[OHLCBar, ...]
    
    def __post_init__(self) -> None:
        if len(self.bars) < 1:
            raise ValueError("PriceHistory requires at least 1 bar")
    
    @property
    def closes(self) -> tuple[float, ...]:
        """Extract close prices."""
        return tuple(bar.close for bar in self.bars)
    
    @property
    def highs(self) -> tuple[float, ...]:
        """Extract high prices."""
        return tuple(bar.high for bar in self.bars)
    
    @property
    def lows(self) -> tuple[float, ...]:
        """Extract low prices."""
        return tuple(bar.low for bar in self.bars)
    
    @property
    def latest_bar(self) -> OHLCBar:
        """Most recent bar."""
        return self.bars[-1]
    
    @property
    def latest_close(self) -> float:
        """Most recent close price."""
        return self.bars[-1].close


@dataclass(frozen=True)
class IVData:
    """
    Implied Volatility data for regime classification.
    
    All values are expressed as decimals (e.g., 0.20 = 20% IV).
    """
    
    symbol: str
    current_iv: float              # Current at-the-money IV
    iv_rank: float                 # IV Rank (0.0 to 1.0) — where IV is vs 52-week range
    iv_percentile: float           # IV Percentile (0.0 to 1.0) — % of days IV was lower
    iv_history: tuple[float, ...]  # Historical IV values (oldest first)
    
    def __post_init__(self) -> None:
        if not 0.0 <= self.iv_rank <= 1.0:
            raise ValueError(f"iv_rank must be between 0 and 1, got {self.iv_rank}")
        if not 0.0 <= self.iv_percentile <= 1.0:
            raise ValueError(f"iv_percentile must be between 0 and 1, got {self.iv_percentile}")
        if self.current_iv < 0:
            raise ValueError("current_iv cannot be negative")


@dataclass(frozen=True)
class TermStructure:
    """
    Options IV Term Structure (front month vs back month).
    
    Used to detect contango/backwardation in volatility.
    All IV values are decimals (e.g., 0.18 = 18%).
    """
    
    symbol: str
    front_month_iv: float    # Near-term expiration IV (e.g., 30 DTE)
    back_month_iv: float     # Further expiration IV (e.g., 60 DTE)
    front_month_dte: int     # Days to expiration for front month
    back_month_dte: int      # Days to expiration for back month
    
    @property
    def slope(self) -> float:
        """
        Term structure slope.
        
        Negative = backwardation (front > back) — typically stress/fear
        Positive = contango (back > front) — typically normal/complacent
        
        Returns the ratio: (back - front) / front
        """
        if self.front_month_iv == 0:
            return 0.0
        return (self.back_month_iv - self.front_month_iv) / self.front_month_iv
    
    @property
    def is_backwardated(self) -> bool:
        """True if term structure is inverted (front > back)."""
        return self.front_month_iv > self.back_month_iv
    
    @property
    def is_contango(self) -> bool:
        """True if term structure is normal (back > front)."""
        return self.back_month_iv > self.front_month_iv


@dataclass(frozen=True)
class MacroEvent:
    """A single scheduled macro event."""
    
    event_type: MacroEventType
    event_date: date
    is_high_impact: bool = True


@dataclass
class EventCalendar:
    """
    Upcoming macro events that may impact options risk.
    
    Used to determine if short premium strategies should be avoided.
    """
    
    events: list[MacroEvent] = field(default_factory=list)
    
    def events_within_days(self, reference_date: date, days: int) -> list[MacroEvent]:
        """Return events occurring within N days of reference date."""
        result = []
        for event in self.events:
            delta = (event.event_date - reference_date).days
            if 0 <= delta <= days:
                result.append(event)
        return result
    
    def high_impact_events_within_days(
        self, reference_date: date, days: int
    ) -> list[MacroEvent]:
        """Return high-impact events within N days."""
        return [
            e for e in self.events_within_days(reference_date, days)
            if e.is_high_impact
        ]


@dataclass(frozen=True)
class MarketData:
    """
    Complete market data snapshot for regime detection.
    
    This is the primary input to the regime detection engine.
    """
    
    as_of_date: date
    price_history: PriceHistory
    iv_data: IVData
    term_structure: TermStructure
    event_calendar: EventCalendar
    
    def __post_init__(self) -> None:
        symbols = {
            self.price_history.symbol,
            self.iv_data.symbol,
            self.term_structure.symbol,
        }
        if len(symbols) > 1:
            raise ValueError(
                f"Symbol mismatch in MarketData: {symbols}"
            )
    
    @property
    def symbol(self) -> str:
        """The underlying symbol for this data."""
        return self.price_history.symbol
