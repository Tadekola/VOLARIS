"""
Models for Iron Condor Strategy Engine

Defines the core data structures for option legs, strategy candidates,
and supporting types for the IC generation pipeline.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional


class OptionType(Enum):
    """Option type - call or put."""
    CALL = "call"
    PUT = "put"


class LegSide(Enum):
    """Position side - long or short."""
    LONG = "long"
    SHORT = "short"


@dataclass(frozen=True)
class GreeksSnapshot:
    """
    Greeks for an option or aggregate position.
    
    All values are per-contract (multiply by quantity for position greeks).
    """
    
    delta: float
    """Rate of change of option price with respect to underlying price."""
    
    gamma: float
    """Rate of change of delta with respect to underlying price."""
    
    theta: float
    """Time decay per day (typically negative for long options)."""
    
    vega: float
    """Sensitivity to 1% change in implied volatility."""
    
    rho: float = 0.0
    """Sensitivity to interest rate changes (often negligible)."""
    
    def __add__(self, other: "GreeksSnapshot") -> "GreeksSnapshot":
        """Add two greek snapshots together."""
        return GreeksSnapshot(
            delta=self.delta + other.delta,
            gamma=self.gamma + other.gamma,
            theta=self.theta + other.theta,
            vega=self.vega + other.vega,
            rho=self.rho + other.rho,
        )
    
    def __mul__(self, scalar: float) -> "GreeksSnapshot":
        """Multiply greeks by a scalar (e.g., quantity)."""
        return GreeksSnapshot(
            delta=self.delta * scalar,
            gamma=self.gamma * scalar,
            theta=self.theta * scalar,
            vega=self.vega * scalar,
            rho=self.rho * scalar,
        )
    
    def __rmul__(self, scalar: float) -> "GreeksSnapshot":
        """Right multiply for scalar * greeks."""
        return self.__mul__(scalar)
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "delta": round(self.delta, 4),
            "gamma": round(self.gamma, 4),
            "theta": round(self.theta, 4),
            "vega": round(self.vega, 4),
            "rho": round(self.rho, 4),
        }


@dataclass(frozen=True)
class OptionQuote:
    """
    Quote data for a single option contract.
    
    Represents a point-in-time snapshot of an option's market data.
    """
    
    symbol: str
    """Option symbol or identifier."""
    
    underlying: str
    """Underlying symbol (e.g., 'SPY')."""
    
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
    """Implied volatility (annualized, as decimal)."""
    
    greeks: Optional[GreeksSnapshot] = None
    """Greeks if available from data source."""
    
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
        """Spread as percentage of mid price."""
        if self.mid <= 0:
            return float('inf')
        return self.spread / self.mid
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "symbol": self.symbol,
            "underlying": self.underlying,
            "expiration": self.expiration.isoformat(),
            "strike": self.strike,
            "option_type": self.option_type.value,
            "bid": self.bid,
            "ask": self.ask,
            "mid": self.mid,
            "implied_volatility": self.implied_volatility,
            "greeks": self.greeks.to_dict() if self.greeks else None,
        }


@dataclass(frozen=True)
class OptionLeg:
    """
    A single leg of a multi-leg option strategy.
    
    Represents one option contract with position direction and quantity.
    """
    
    option: OptionQuote
    """The underlying option quote."""
    
    side: LegSide
    """Long or short position."""
    
    quantity: int = 1
    """Number of contracts (always positive)."""
    
    @property
    def is_long(self) -> bool:
        """Whether this is a long position."""
        return self.side == LegSide.LONG
    
    @property
    def is_short(self) -> bool:
        """Whether this is a short position."""
        return self.side == LegSide.SHORT
    
    @property
    def signed_quantity(self) -> int:
        """Quantity with sign (negative for short)."""
        return self.quantity if self.is_long else -self.quantity
    
    @property
    def entry_price(self) -> float:
        """
        Expected entry price using mid-market.
        
        For long positions: pay the mid (debit)
        For short positions: receive the mid (credit)
        """
        return self.option.mid
    
    @property
    def entry_debit_credit(self) -> float:
        """
        Net debit (positive) or credit (negative) for this leg.
        
        Long = debit (pay premium) = positive
        Short = credit (receive premium) = negative
        """
        if self.is_long:
            return self.option.mid * self.quantity
        else:
            return -self.option.mid * self.quantity
    
    @property
    def position_greeks(self) -> Optional[GreeksSnapshot]:
        """Greeks adjusted for position size and direction."""
        if self.option.greeks is None:
            return None
        return self.option.greeks * self.signed_quantity
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "strike": self.option.strike,
            "option_type": self.option.option_type.value,
            "expiration": self.option.expiration.isoformat(),
            "side": self.side.value,
            "quantity": self.quantity,
            "entry_price": round(self.entry_price, 2),
            "greeks": self.position_greeks.to_dict() if self.position_greeks else None,
        }


@dataclass(frozen=True)
class UnderlyingSnapshot:
    """
    Snapshot of underlying asset data.
    
    Provides current price and volatility context for strategy construction.
    """
    
    symbol: str
    """Underlying symbol (e.g., 'SPY')."""
    
    price: float
    """Current spot price."""
    
    timestamp: datetime
    """Timestamp of the snapshot."""
    
    iv_rank: float = 0.5
    """IV Rank (0-1), where current IV sits in 52-week range."""
    
    iv_percentile: float = 0.5
    """IV Percentile (0-1), % of days with lower IV."""
    
    historical_volatility: float = 0.0
    """Realized/historical volatility (annualized)."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "symbol": self.symbol,
            "price": self.price,
            "timestamp": self.timestamp.isoformat(),
            "iv_rank": self.iv_rank,
            "iv_percentile": self.iv_percentile,
        }


@dataclass
class OptionChainSnapshot:
    """
    Snapshot of an option chain for a single underlying.
    
    Contains all available quotes organized by expiration.
    """
    
    underlying: UnderlyingSnapshot
    """Underlying asset snapshot."""
    
    quotes: list[OptionQuote]
    """All option quotes in the chain."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """Timestamp of the chain snapshot."""
    
    @property
    def expirations(self) -> list[date]:
        """Unique expiration dates, sorted."""
        return sorted(set(q.expiration for q in self.quotes))
    
    @property
    def strikes(self) -> list[float]:
        """Unique strikes, sorted."""
        return sorted(set(q.strike for q in self.quotes))
    
    def get_quotes_for_expiration(self, expiration: date) -> list[OptionQuote]:
        """Get all quotes for a specific expiration."""
        return [q for q in self.quotes if q.expiration == expiration]
    
    def get_calls(self, expiration: date) -> list[OptionQuote]:
        """Get call quotes for an expiration, sorted by strike."""
        calls = [
            q for q in self.quotes
            if q.expiration == expiration and q.option_type == OptionType.CALL
        ]
        return sorted(calls, key=lambda q: q.strike)
    
    def get_puts(self, expiration: date) -> list[OptionQuote]:
        """Get put quotes for an expiration, sorted by strike."""
        puts = [
            q for q in self.quotes
            if q.expiration == expiration and q.option_type == OptionType.PUT
        ]
        return sorted(puts, key=lambda q: q.strike)
    
    def get_quote(
        self,
        expiration: date,
        strike: float,
        option_type: OptionType,
    ) -> Optional[OptionQuote]:
        """Get a specific option quote."""
        for q in self.quotes:
            if (
                q.expiration == expiration
                and q.strike == strike
                and q.option_type == option_type
            ):
                return q
        return None
    
    def find_strike_by_delta(
        self,
        expiration: date,
        option_type: OptionType,
        target_delta: float,
    ) -> Optional[OptionQuote]:
        """
        Find the option closest to a target delta.
        
        Args:
            expiration: Target expiration
            option_type: CALL or PUT
            target_delta: Target delta (e.g., 0.16 for calls, -0.16 for puts)
        
        Returns:
            The OptionQuote closest to target delta, or None if not found
        """
        quotes = [
            q for q in self.quotes
            if q.expiration == expiration
            and q.option_type == option_type
            and q.greeks is not None
        ]
        
        if not quotes:
            return None
        
        return min(quotes, key=lambda q: abs(q.greeks.delta - target_delta))


@dataclass(frozen=True)
class StrategyDiagnostics:
    """
    Diagnostic information for a strategy candidate.
    
    Explains construction decisions for auditability.
    """
    
    construction_method: str
    """How strikes were selected (e.g., 'delta_based', 'percentile_based')."""
    
    short_put_selection: str
    """Reason for short put strike selection."""
    
    short_call_selection: str
    """Reason for short call strike selection."""
    
    wing_width_rationale: str
    """Explanation of wing width choice."""
    
    regime_adjustments: tuple[str, ...] = field(default_factory=tuple)
    """Any regime-driven adjustments applied."""
    
    warnings: tuple[str, ...] = field(default_factory=tuple)
    """Any warnings about the candidate."""
    
    rejection_reason: Optional[str] = None
    """If candidate was rejected, why."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "construction_method": self.construction_method,
            "short_put_selection": self.short_put_selection,
            "short_call_selection": self.short_call_selection,
            "wing_width_rationale": self.wing_width_rationale,
            "regime_adjustments": list(self.regime_adjustments),
            "warnings": list(self.warnings),
            "rejection_reason": self.rejection_reason,
        }


@dataclass(frozen=True)
class StrategyCandidate:
    """
    A complete strategy candidate ready for sizing and execution.
    
    Contains all information needed to evaluate and potentially execute
    an Iron Condor (or other multi-leg strategy).
    """
    
    strategy_type: str
    """Strategy type identifier (e.g., 'iron_condor')."""
    
    underlying: str
    """Underlying symbol."""
    
    expiration: date
    """Expiration date."""
    
    legs: tuple[OptionLeg, ...]
    """Option legs comprising the strategy."""
    
    max_profit: float
    """Maximum profit (credit received for IC)."""
    
    max_loss: float
    """Maximum loss (wing width - credit)."""
    
    breakeven_low: float
    """Lower breakeven price."""
    
    breakeven_high: float
    """Upper breakeven price."""
    
    probability_of_profit: float
    """Estimated probability of profit (0-1)."""
    
    greeks: GreeksSnapshot
    """Aggregate position greeks."""
    
    diagnostics: StrategyDiagnostics
    """Construction diagnostics."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When the candidate was generated."""
    
    @property
    def days_to_expiration(self) -> int:
        """Days until expiration."""
        return (self.expiration - date.today()).days
    
    @property
    def return_on_risk(self) -> float:
        """Max profit / max loss ratio."""
        if self.max_loss <= 0:
            return 0.0
        return self.max_profit / self.max_loss
    
    @property
    def credit_received(self) -> float:
        """Net credit received (same as max_profit for IC)."""
        return self.max_profit
    
    @property
    def short_put_strike(self) -> Optional[float]:
        """Short put strike (if present)."""
        for leg in self.legs:
            if leg.is_short and leg.option.option_type == OptionType.PUT:
                return leg.option.strike
        return None
    
    @property
    def short_call_strike(self) -> Optional[float]:
        """Short call strike (if present)."""
        for leg in self.legs:
            if leg.is_short and leg.option.option_type == OptionType.CALL:
                return leg.option.strike
        return None
    
    @property
    def long_put_strike(self) -> Optional[float]:
        """Long put strike (if present)."""
        for leg in self.legs:
            if leg.is_long and leg.option.option_type == OptionType.PUT:
                return leg.option.strike
        return None
    
    @property
    def long_call_strike(self) -> Optional[float]:
        """Long call strike (if present)."""
        for leg in self.legs:
            if leg.is_long and leg.option.option_type == OptionType.CALL:
                return leg.option.strike
        return None
    
    @property
    def put_wing_width(self) -> float:
        """Width of put spread."""
        sp = self.short_put_strike
        lp = self.long_put_strike
        if sp is None or lp is None:
            return 0.0
        return sp - lp
    
    @property
    def call_wing_width(self) -> float:
        """Width of call spread."""
        sc = self.short_call_strike
        lc = self.long_call_strike
        if sc is None or lc is None:
            return 0.0
        return lc - sc
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "strategy_type": self.strategy_type,
            "underlying": self.underlying,
            "expiration": self.expiration.isoformat(),
            "days_to_expiration": self.days_to_expiration,
            "legs": [leg.to_dict() for leg in self.legs],
            "max_profit": round(self.max_profit, 2),
            "max_loss": round(self.max_loss, 2),
            "return_on_risk": round(self.return_on_risk, 4),
            "breakeven_low": round(self.breakeven_low, 2),
            "breakeven_high": round(self.breakeven_high, 2),
            "probability_of_profit": round(self.probability_of_profit, 4),
            "greeks": self.greeks.to_dict(),
            "diagnostics": self.diagnostics.to_dict(),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            f"=== {self.strategy_type.upper()} on {self.underlying} ===",
            f"Expiration: {self.expiration} ({self.days_to_expiration} DTE)",
            "",
            "Structure:",
            f"  Long Put:  ${self.long_put_strike}",
            f"  Short Put: ${self.short_put_strike}",
            f"  Short Call: ${self.short_call_strike}",
            f"  Long Call: ${self.long_call_strike}",
            "",
            "Risk/Reward:",
            f"  Max Profit: ${self.max_profit:.2f}",
            f"  Max Loss:   ${self.max_loss:.2f}",
            f"  Return on Risk: {self.return_on_risk:.1%}",
            f"  POP: {self.probability_of_profit:.1%}",
            "",
            f"Breakevens: ${self.breakeven_low:.2f} - ${self.breakeven_high:.2f}",
            "",
            "Greeks:",
            f"  Delta: {self.greeks.delta:+.3f}",
            f"  Gamma: {self.greeks.gamma:+.4f}",
            f"  Theta: {self.greeks.theta:+.2f}",
            f"  Vega:  {self.greeks.vega:+.2f}",
        ]
        
        if self.diagnostics.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.diagnostics.warnings:
                lines.append(f"  ⚠ {w}")
        
        return "\n".join(lines)
