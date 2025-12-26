"""
Models for Position Sizing Engine

Defines portfolio state, sized trade intents, rejections, and diagnostics.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class RejectionReason(Enum):
    """Reason codes for sizing rejections."""
    
    STRATEGY_NOT_ALLOWED = "strategy_not_allowed"
    """Strategy type is not permitted by PermissionState."""
    
    PORTFOLIO_RISK_EXCEEDED = "portfolio_risk_exceeded"
    """Adding this trade would exceed total portfolio risk cap."""
    
    BUCKET_CAPACITY_EXCEEDED = "bucket_capacity_exceeded"
    """Strategy bucket allocation limit has been reached."""
    
    INSUFFICIENT_RISK_BUDGET = "insufficient_risk_budget"
    """Allowed risk is too small to size even 1 contract."""
    
    CONFIDENCE_TOO_LOW = "confidence_too_low"
    """RegimeState confidence is below minimum threshold."""
    
    INVALID_CANDIDATE = "invalid_candidate"
    """StrategyCandidate has invalid or missing data."""
    
    MAX_CONCURRENT_REACHED = "max_concurrent_reached"
    """Maximum concurrent trades for this strategy reached."""


@dataclass(frozen=True)
class StrategyBucketRisk:
    """Current risk allocation for a strategy bucket."""
    
    strategy_type: str
    """Strategy type identifier."""
    
    current_risk: float
    """Current dollar risk in this bucket."""
    
    current_risk_pct: float
    """Current risk as % of equity."""
    
    open_positions: int
    """Number of open positions in this bucket."""
    
    max_alloc_pct: float
    """Maximum allocation percentage for this bucket."""


@dataclass
class PortfolioSnapshot:
    """
    Current state of the portfolio for sizing decisions.
    
    This is a point-in-time view of portfolio risk.
    """
    
    account_equity: float
    """Total account equity (cash + positions value)."""
    
    current_open_risk: float
    """Total current risk across all open positions (dollars)."""
    
    strategy_buckets: dict[str, StrategyBucketRisk]
    """Risk allocation by strategy type."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """Timestamp of the snapshot."""
    
    @property
    def current_open_risk_pct(self) -> float:
        """Current open risk as percentage of equity."""
        if self.account_equity <= 0:
            return 0.0
        return self.current_open_risk / self.account_equity
    
    @property
    def total_open_positions(self) -> int:
        """Total number of open positions across all buckets."""
        return sum(b.open_positions for b in self.strategy_buckets.values())
    
    def get_bucket_risk(self, strategy_type: str) -> Optional[StrategyBucketRisk]:
        """Get risk info for a specific strategy bucket."""
        return self.strategy_buckets.get(strategy_type)
    
    def get_bucket_remaining_pct(self, strategy_type: str, max_alloc_pct: float) -> float:
        """Get remaining allocation capacity for a strategy bucket."""
        bucket = self.strategy_buckets.get(strategy_type)
        if bucket is None:
            return max_alloc_pct
        return max(0.0, max_alloc_pct - bucket.current_risk_pct)
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "account_equity": self.account_equity,
            "current_open_risk": self.current_open_risk,
            "current_open_risk_pct": f"{self.current_open_risk_pct:.2%}",
            "total_open_positions": self.total_open_positions,
            "strategy_buckets": {
                k: {
                    "current_risk": v.current_risk,
                    "current_risk_pct": f"{v.current_risk_pct:.2%}",
                    "open_positions": v.open_positions,
                }
                for k, v in self.strategy_buckets.items()
            },
        }


@dataclass(frozen=True)
class SizingDiagnostics:
    """
    Diagnostic information for a sizing decision.
    
    Explains how the sizing was calculated for auditability.
    """
    
    base_risk_pct: float
    """Base risk percentage before adjustments."""
    
    adjusted_risk_pct: float
    """Risk percentage after regime adjustments."""
    
    allowed_risk_dollars: float
    """Final allowed risk in dollars."""
    
    per_contract_risk: float
    """Risk per contract in dollars."""
    
    raw_contracts: float
    """Contracts before floor (may be fractional)."""
    
    regime_adjustment_applied: bool
    """Whether regime confidence adjustment was applied."""
    
    regime_multiplier: float
    """Multiplier from RegimeState risk_multipliers."""
    
    confidence_reduction_applied: bool
    """Whether low confidence reduction was applied."""
    
    portfolio_cap_binding: bool
    """Whether portfolio cap limited the sizing."""
    
    bucket_cap_binding: bool
    """Whether strategy bucket cap limited the sizing."""
    
    warnings: tuple[str, ...] = field(default_factory=tuple)
    """Any warnings about the sizing."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "base_risk_pct": f"{self.base_risk_pct:.2%}",
            "adjusted_risk_pct": f"{self.adjusted_risk_pct:.2%}",
            "allowed_risk_dollars": round(self.allowed_risk_dollars, 2),
            "per_contract_risk": round(self.per_contract_risk, 2),
            "raw_contracts": round(self.raw_contracts, 2),
            "regime_adjustment_applied": self.regime_adjustment_applied,
            "regime_multiplier": self.regime_multiplier,
            "confidence_reduction_applied": self.confidence_reduction_applied,
            "portfolio_cap_binding": self.portfolio_cap_binding,
            "bucket_cap_binding": self.bucket_cap_binding,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class SizedTradeIntent:
    """
    An approved trade with sizing information.
    
    This represents a fully sized trade ready for execution consideration.
    """
    
    strategy_type: str
    """Strategy type identifier."""
    
    candidate_id: str
    """Unique identifier for the underlying StrategyCandidate."""
    
    underlying: str
    """Underlying symbol."""
    
    contracts: int
    """Number of contracts to trade."""
    
    per_contract_max_loss: float
    """Maximum loss per contract in dollars."""
    
    total_max_loss: float
    """Total maximum loss for this trade in dollars."""
    
    percent_of_equity: float
    """Total max loss as percentage of account equity."""
    
    risk_bucket: str
    """Strategy bucket this trade belongs to."""
    
    diagnostics: SizingDiagnostics
    """Sizing decision diagnostics."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When the sizing was calculated."""
    
    @property
    def is_valid(self) -> bool:
        """Whether this is a valid sized trade."""
        return self.contracts >= 1
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "strategy_type": self.strategy_type,
            "candidate_id": self.candidate_id,
            "underlying": self.underlying,
            "contracts": self.contracts,
            "per_contract_max_loss": round(self.per_contract_max_loss, 2),
            "total_max_loss": round(self.total_max_loss, 2),
            "percent_of_equity": f"{self.percent_of_equity:.2%}",
            "risk_bucket": self.risk_bucket,
            "diagnostics": self.diagnostics.to_dict(),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            f"=== SIZED TRADE: {self.strategy_type.upper()} ===",
            f"Underlying: {self.underlying}",
            f"Contracts: {self.contracts}",
            "",
            "Risk:",
            f"  Per Contract: ${self.per_contract_max_loss:.2f}",
            f"  Total Max Loss: ${self.total_max_loss:.2f}",
            f"  % of Equity: {self.percent_of_equity:.2%}",
            "",
            f"Risk Bucket: {self.risk_bucket}",
        ]
        
        if self.diagnostics.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.diagnostics.warnings:
                lines.append(f"  ⚠ {w}")
        
        return "\n".join(lines)


@dataclass(frozen=True)
class SizingRejection:
    """
    A rejected sizing request with reason codes.
    
    Explains why a trade could not be sized.
    """
    
    strategy_type: str
    """Strategy type identifier."""
    
    candidate_id: str
    """Unique identifier for the underlying StrategyCandidate."""
    
    reason: RejectionReason
    """Primary rejection reason code."""
    
    reason_details: str
    """Human-readable explanation."""
    
    requested_risk: float
    """Risk that was requested (dollars)."""
    
    available_capacity: float
    """Available capacity (dollars)."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When the rejection occurred."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "strategy_type": self.strategy_type,
            "candidate_id": self.candidate_id,
            "reason": self.reason.value,
            "reason_details": self.reason_details,
            "requested_risk": round(self.requested_risk, 2),
            "available_capacity": round(self.available_capacity, 2),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        return (
            f"REJECTED: {self.strategy_type}\n"
            f"Reason: {self.reason.value}\n"
            f"Details: {self.reason_details}\n"
            f"Requested: ${self.requested_risk:.2f} | Available: ${self.available_capacity:.2f}"
        )
