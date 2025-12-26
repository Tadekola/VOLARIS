"""
Models for Trade Management Engine

Defines management actions, urgency levels, and decision structures.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ManagementAction(Enum):
    """Recommended action for a position."""
    
    HOLD = "hold"
    """No action needed - continue holding."""
    
    TAKE_PROFIT = "take_profit"
    """Close position to capture profits."""
    
    CUT_LOSS = "cut_loss"
    """Close position to limit losses."""
    
    EXIT_TIME = "exit_time"
    """Close position due to time/DTE constraints."""
    
    ADJUST = "adjust"
    """Position adjustment warranted."""
    
    ROLL = "roll"
    """Roll position to new expiration."""
    
    FORCE_EXIT = "force_exit"
    """Immediate exit required (event risk, etc.)."""


class Urgency(Enum):
    """Urgency level for the recommended action."""
    
    LOW = "low"
    """Can be addressed at next review cycle."""
    
    MEDIUM = "medium"
    """Should be addressed today."""
    
    HIGH = "high"
    """Immediate action required."""


@dataclass
class PositionMetrics:
    """
    Current metrics for an open position.
    
    These are provided as inputs to the management engine.
    """
    
    position_id: str
    """Unique identifier for the position."""
    
    strategy_type: str
    """Strategy type (iron_condor, etc.)."""
    
    underlying: str
    """Underlying symbol."""
    
    # Entry metrics
    entry_credit_or_debit: float
    """Entry price per share (negative = credit, positive = debit)."""
    
    entry_max_loss: float
    """Maximum loss at entry (per contract, dollars)."""
    
    entry_dte: int
    """Days to expiration at entry."""
    
    contracts: int
    """Number of contracts."""
    
    # Current metrics
    current_mark: float
    """Current mark price per share."""
    
    current_dte: int
    """Current days to expiration."""
    
    unrealized_pnl: float
    """Unrealized P&L in dollars (positive = profit)."""
    
    # Optional metrics
    front_leg_dte: Optional[int] = None
    """DTE of front leg (for calendars/diagonals)."""
    
    current_delta: Optional[float] = None
    """Current position delta."""
    
    current_vega: Optional[float] = None
    """Current position vega."""
    
    current_theta: Optional[float] = None
    """Current position theta."""
    
    @property
    def max_profit(self) -> float:
        """Maximum profit for this position (credit strategies)."""
        if self.entry_credit_or_debit < 0:
            # Credit strategy - max profit is credit received
            return abs(self.entry_credit_or_debit) * self.contracts * 100
        else:
            # Debit strategy - estimate from entry metrics
            return self.entry_max_loss * 0.5 * self.contracts  # Rough estimate
    
    @property
    def total_max_loss(self) -> float:
        """Total maximum loss for this position."""
        return self.entry_max_loss * self.contracts
    
    @property
    def profit_pct(self) -> float:
        """Current profit as percentage of max profit."""
        if self.max_profit <= 0:
            return 0.0
        return self.unrealized_pnl / self.max_profit
    
    @property
    def loss_pct(self) -> float:
        """Current loss as percentage of max loss."""
        if self.total_max_loss <= 0:
            return 0.0
        if self.unrealized_pnl >= 0:
            return 0.0
        return abs(self.unrealized_pnl) / self.total_max_loss
    
    @property
    def is_short_premium(self) -> bool:
        """Whether this is a short premium strategy."""
        return self.strategy_type in ("iron_condor", "broken_wing_butterfly")
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "position_id": self.position_id,
            "strategy_type": self.strategy_type,
            "underlying": self.underlying,
            "contracts": self.contracts,
            "entry_credit_or_debit": self.entry_credit_or_debit,
            "entry_max_loss": self.entry_max_loss,
            "entry_dte": self.entry_dte,
            "current_mark": self.current_mark,
            "current_dte": self.current_dte,
            "unrealized_pnl": round(self.unrealized_pnl, 2),
            "profit_pct": f"{self.profit_pct:.1%}",
            "loss_pct": f"{self.loss_pct:.1%}",
        }


@dataclass
class TradeManagementDecision:
    """
    Decision output from the trade management engine.
    
    Contains the recommended action and full audit trail.
    """
    
    position_id: str
    """Position this decision applies to."""
    
    strategy_type: str
    """Strategy type of the position."""
    
    underlying: str
    """Underlying symbol."""
    
    action: ManagementAction
    """Recommended action."""
    
    urgency: Urgency
    """Urgency level of the action."""
    
    reason_codes: tuple[str, ...]
    """Machine-readable reason codes."""
    
    notes: tuple[str, ...]
    """Human-readable notes explaining the decision."""
    
    triggered_rules: tuple[str, ...]
    """Which rules triggered this decision."""
    
    metrics_snapshot: dict
    """Snapshot of metrics at decision time."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When the decision was made."""
    
    @property
    def requires_action(self) -> bool:
        """Whether this decision requires action (not HOLD)."""
        return self.action != ManagementAction.HOLD
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "position_id": self.position_id,
            "strategy_type": self.strategy_type,
            "underlying": self.underlying,
            "action": self.action.value,
            "urgency": self.urgency.value,
            "reason_codes": list(self.reason_codes),
            "notes": list(self.notes),
            "triggered_rules": list(self.triggered_rules),
            "requires_action": self.requires_action,
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            f"=== {self.position_id}: {self.action.value.upper()} ===",
            f"Strategy: {self.strategy_type}",
            f"Underlying: {self.underlying}",
            f"Urgency: {self.urgency.value.upper()}",
            "",
            "Triggered Rules:",
        ]
        
        for rule in self.triggered_rules:
            lines.append(f"  - {rule}")
        
        lines.append("")
        lines.append("Notes:")
        for note in self.notes:
            lines.append(f"  {note}")
        
        return "\n".join(lines)
