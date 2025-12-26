"""
Models for Trade Ticket System

Defines broker-neutral ticket structures for manual execution.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Optional
import json
import hashlib


class LegAction(Enum):
    """Action for a ticket leg."""
    BUY = "BUY"
    SELL = "SELL"


class OptionSide(Enum):
    """Option type."""
    CALL = "CALL"
    PUT = "PUT"


@dataclass(frozen=True)
class TicketLeg:
    """A single leg of a trade ticket."""
    
    action: LegAction
    """BUY or SELL."""
    
    quantity: int
    """Number of contracts."""
    
    option_type: OptionSide
    """CALL or PUT."""
    
    strike: float
    """Strike price."""
    
    expiration: date
    """Expiration date."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "action": self.action.value,
            "quantity": self.quantity,
            "option_type": self.option_type.value,
            "strike": self.strike,
            "expiration": self.expiration.isoformat(),
        }
    
    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.to_dict())


@dataclass(frozen=True)
class PriceGuidance:
    """Price guidance for order entry."""
    
    target_limit: float
    """Target limit price (mid-market or better)."""
    
    mid_price: Optional[float]
    """Mid-market price if available."""
    
    conservative_limit: float
    """Conservative limit with haircut applied."""
    
    is_credit: bool
    """True if this is a credit (negative price = receive premium)."""
    
    haircut_pct: float
    """Haircut percentage applied for conservative limit."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "target_limit": round(self.target_limit, 2),
            "mid_price": round(self.mid_price, 2) if self.mid_price else None,
            "conservative_limit": round(self.conservative_limit, 2),
            "is_credit": self.is_credit,
            "haircut_pct": f"{self.haircut_pct:.1%}",
        }


@dataclass(frozen=True)
class RiskSummary:
    """Risk summary for the trade."""
    
    max_profit: float
    """Maximum profit in dollars."""
    
    max_loss: float
    """Maximum loss in dollars."""
    
    breakeven_low: float
    """Lower breakeven price."""
    
    breakeven_high: float
    """Upper breakeven price."""
    
    pop_estimate: Optional[float]
    """Probability of profit estimate (0-1)."""
    
    contracts: int
    """Number of contracts."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "max_profit": round(self.max_profit, 2),
            "max_loss": round(self.max_loss, 2),
            "breakeven_low": round(self.breakeven_low, 2),
            "breakeven_high": round(self.breakeven_high, 2),
            "pop_estimate": f"{self.pop_estimate:.0%}" if self.pop_estimate else None,
            "contracts": self.contracts,
        }


@dataclass(frozen=True)
class ManagementPlan:
    """Management plan for the position."""
    
    profit_target_rule: str
    """When to take profits."""
    
    loss_cut_rule: str
    """When to cut losses."""
    
    time_exit_rule: str
    """Time-based exit rule."""
    
    additional_notes: tuple[str, ...] = field(default_factory=tuple)
    """Additional management notes."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "profit_target_rule": self.profit_target_rule,
            "loss_cut_rule": self.loss_cut_rule,
            "time_exit_rule": self.time_exit_rule,
            "additional_notes": list(self.additional_notes),
        }


@dataclass(frozen=True)
class TicketContext:
    """Context information for the ticket."""
    
    regime_summary: str
    """Regime state summary."""
    
    confidence: float
    """Regime confidence level."""
    
    selection_score: float
    """Selection score from Phase 6."""
    
    score_breakdown: dict
    """Score breakdown components."""
    
    sizing_summary: str
    """Sizing diagnostics summary."""
    
    warnings: tuple[str, ...]
    """Any warnings about this trade."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "regime_summary": self.regime_summary,
            "confidence": f"{self.confidence:.0%}",
            "selection_score": round(self.selection_score, 1),
            "score_breakdown": self.score_breakdown,
            "sizing_summary": self.sizing_summary,
            "warnings": list(self.warnings),
        }


@dataclass
class TradeTicket:
    """
    Complete trade ticket for manual execution.
    
    Contains all information needed to enter the trade manually
    at a broker, plus context and management guidance.
    """
    
    ticket_id: str
    """Stable, idempotent ticket identifier."""
    
    generated_at: datetime
    """When the ticket was generated."""
    
    underlying: str
    """Underlying symbol."""
    
    strategy_type: str
    """Strategy type identifier."""
    
    expiration: date
    """Primary expiration date."""
    
    legs: tuple[TicketLeg, ...]
    """Legs comprising the trade."""
    
    price_guidance: PriceGuidance
    """Price guidance for order entry."""
    
    risk_summary: RiskSummary
    """Risk summary for the trade."""
    
    management_plan: ManagementPlan
    """Management plan for the position."""
    
    context: TicketContext
    """Context information."""
    
    far_expiration: Optional[date] = None
    """Far expiration for calendar/diagonal spreads."""
    
    @property
    def contracts(self) -> int:
        """Number of contracts (from first leg)."""
        if self.legs:
            return self.legs[0].quantity
        return 0
    
    @property
    def days_to_expiration(self) -> int:
        """Days until primary expiration."""
        return (self.expiration - date.today()).days
    
    @property
    def total_legs(self) -> int:
        """Total number of legs."""
        return len(self.legs)
    
    def legs_json(self) -> str:
        """Serialize legs to JSON string."""
        return json.dumps([leg.to_dict() for leg in self.legs])
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "ticket_id": self.ticket_id,
            "generated_at": self.generated_at.isoformat(),
            "underlying": self.underlying,
            "strategy_type": self.strategy_type,
            "expiration": self.expiration.isoformat(),
            "far_expiration": self.far_expiration.isoformat() if self.far_expiration else None,
            "contracts": self.contracts,
            "days_to_expiration": self.days_to_expiration,
            "legs": [leg.to_dict() for leg in self.legs],
            "price_guidance": self.price_guidance.to_dict(),
            "risk_summary": self.risk_summary.to_dict(),
            "management_plan": self.management_plan.to_dict(),
            "context": self.context.to_dict(),
        }
    
    def to_csv_row(self) -> dict:
        """Generate a flat dictionary for CSV export."""
        return {
            "ticket_id": self.ticket_id,
            "underlying": self.underlying,
            "strategy_type": self.strategy_type,
            "expiration": self.expiration.isoformat(),
            "legs_json": self.legs_json(),
            "contracts": self.contracts,
            "target_limit": self.price_guidance.target_limit,
            "max_loss": self.risk_summary.max_loss,
            "max_profit": self.risk_summary.max_profit,
            "breakevens": f"{self.risk_summary.breakeven_low}-{self.risk_summary.breakeven_high}",
            "pop_estimate": self.risk_summary.pop_estimate,
            "regime": self.context.regime_summary,
            "confidence": self.context.confidence,
            "score": self.context.selection_score,
            "created_at": self.generated_at.isoformat(),
        }


def generate_ticket_id(
    underlying: str,
    strategy_type: str,
    expiration: date,
    timestamp: datetime,
) -> str:
    """
    Generate a stable, idempotent ticket ID.
    
    Based on underlying, strategy, expiration, and timestamp.
    """
    # Create a deterministic hash from components
    components = f"{underlying}_{strategy_type}_{expiration.isoformat()}_{timestamp.strftime('%Y%m%d%H%M%S')}"
    hash_suffix = hashlib.md5(components.encode()).hexdigest()[:8]
    
    # Human-readable prefix
    prefix = f"{strategy_type[:2].upper()}_{underlying}_{expiration.strftime('%Y%m%d')}"
    
    return f"{prefix}_{hash_suffix}"
