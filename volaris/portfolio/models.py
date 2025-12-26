"""
Models for Portfolio Risk Aggregation Engine

Defines open positions, aggregated Greeks, and portfolio diagnostics.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
from enum import Enum

from volaris.strategies.iron_condor.models import OptionLeg, GreeksSnapshot


class PositionStatus(Enum):
    """Status of an open position."""
    
    OPEN = "open"
    """Position is currently open."""
    
    CLOSING = "closing"
    """Position has a pending close order."""
    
    EXPIRED = "expired"
    """Position has expired (for tracking)."""


@dataclass
class OpenPosition:
    """
    Represents an open options position in the portfolio.
    
    Broker-neutral representation for risk aggregation.
    """
    
    position_id: str
    """Unique identifier for this position."""
    
    strategy_type: str
    """Strategy type (iron_condor, broken_wing_butterfly, etc.)."""
    
    underlying: str
    """Underlying symbol."""
    
    contracts: int
    """Number of contracts."""
    
    entry_price: float
    """Entry price per share (negative for credit, positive for debit)."""
    
    per_contract_max_loss: float
    """Maximum loss per contract in dollars."""
    
    legs: tuple[OptionLeg, ...] = field(default_factory=tuple)
    """Option legs comprising the position."""
    
    expiration: Optional[date] = None
    """Primary expiration date (nearest for multi-expiration)."""
    
    far_expiration: Optional[date] = None
    """Far expiration for calendar/diagonal spreads."""
    
    entry_date: Optional[date] = None
    """Date the position was opened."""
    
    greeks: Optional[GreeksSnapshot] = None
    """Current aggregated Greeks for this position."""
    
    status: PositionStatus = PositionStatus.OPEN
    """Current status of the position."""
    
    notes: str = ""
    """Optional notes about the position."""
    
    @property
    def total_max_loss(self) -> float:
        """Total maximum loss for this position in dollars."""
        return self.per_contract_max_loss * self.contracts
    
    @property
    def days_to_expiration(self) -> Optional[int]:
        """Days until primary expiration."""
        if self.expiration is None:
            return None
        return (self.expiration - date.today()).days
    
    @property
    def is_near_expiration(self) -> bool:
        """Whether position is within 7 days of expiration."""
        dte = self.days_to_expiration
        return dte is not None and dte <= 7
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "position_id": self.position_id,
            "strategy_type": self.strategy_type,
            "underlying": self.underlying,
            "contracts": self.contracts,
            "entry_price": self.entry_price,
            "per_contract_max_loss": self.per_contract_max_loss,
            "total_max_loss": self.total_max_loss,
            "expiration": self.expiration.isoformat() if self.expiration else None,
            "days_to_expiration": self.days_to_expiration,
            "status": self.status.value,
            "has_greeks": self.greeks is not None,
        }


@dataclass(frozen=True)
class AggregatedGreeks:
    """
    Aggregated portfolio-level Greeks.
    
    All values are in dollar terms (delta dollars, etc.).
    """
    
    net_delta: float
    """Net delta in dollar terms."""
    
    net_gamma: float
    """Net gamma in dollar terms."""
    
    net_theta: float
    """Net theta in dollars per day."""
    
    net_vega: float
    """Net vega in dollar terms."""
    
    positions_with_greeks: int
    """Number of positions that had Greek data."""
    
    positions_missing_greeks: int
    """Number of positions missing Greek data."""
    
    @property
    def greeks_coverage_pct(self) -> float:
        """Percentage of positions with Greek data."""
        total = self.positions_with_greeks + self.positions_missing_greeks
        if total == 0:
            return 0.0
        return self.positions_with_greeks / total
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "net_delta": round(self.net_delta, 2),
            "net_gamma": round(self.net_gamma, 4),
            "net_theta": round(self.net_theta, 2),
            "net_vega": round(self.net_vega, 2),
            "positions_with_greeks": self.positions_with_greeks,
            "positions_missing_greeks": self.positions_missing_greeks,
            "greeks_coverage_pct": f"{self.greeks_coverage_pct:.1%}",
        }


@dataclass(frozen=True)
class ConcentrationWarning:
    """A concentration warning for the portfolio."""
    
    warning_type: str
    """Type of warning (underlying_concentration, bucket_exceeded, etc.)."""
    
    entity: str
    """Entity causing the warning (underlying symbol or strategy type)."""
    
    current_value: float
    """Current risk or allocation value."""
    
    limit_value: float
    """Limit that was exceeded or approached."""
    
    message: str
    """Human-readable warning message."""


@dataclass(frozen=True)
class RiskContributor:
    """A top risk contributor in the portfolio."""
    
    position_id: str
    """Position identifier."""
    
    strategy_type: str
    """Strategy type."""
    
    underlying: str
    """Underlying symbol."""
    
    risk_dollars: float
    """Risk contribution in dollars."""
    
    risk_pct: float
    """Risk as percentage of total portfolio risk."""


@dataclass
class PortfolioDiagnostics:
    """
    Diagnostic information for portfolio aggregation.
    
    Provides transparency into how risk was calculated.
    """
    
    total_positions: int
    """Total number of open positions."""
    
    positions_with_max_loss: int
    """Positions that had per_contract_max_loss defined."""
    
    positions_missing_max_loss: int
    """Positions missing per_contract_max_loss (risk could not be calculated)."""
    
    top_risk_contributors: tuple[RiskContributor, ...]
    """Top 3 risk contributors by dollar amount."""
    
    concentration_warnings: tuple[ConcentrationWarning, ...]
    """Active concentration warnings."""
    
    aggregated_greeks: Optional[AggregatedGreeks]
    """Aggregated portfolio Greeks if available."""
    
    near_expiration_positions: int
    """Number of positions within 7 days of expiration."""
    
    calculation_notes: tuple[str, ...]
    """Notes about how calculations were performed."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When diagnostics were generated."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "total_positions": self.total_positions,
            "positions_with_max_loss": self.positions_with_max_loss,
            "positions_missing_max_loss": self.positions_missing_max_loss,
            "top_risk_contributors": [
                {
                    "position_id": c.position_id,
                    "strategy_type": c.strategy_type,
                    "underlying": c.underlying,
                    "risk_dollars": round(c.risk_dollars, 2),
                    "risk_pct": f"{c.risk_pct:.1%}",
                }
                for c in self.top_risk_contributors
            ],
            "concentration_warnings": [
                {
                    "type": w.warning_type,
                    "entity": w.entity,
                    "message": w.message,
                }
                for w in self.concentration_warnings
            ],
            "aggregated_greeks": self.aggregated_greeks.to_dict() if self.aggregated_greeks else None,
            "near_expiration_positions": self.near_expiration_positions,
            "calculation_notes": list(self.calculation_notes),
        }
