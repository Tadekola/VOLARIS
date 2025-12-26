"""
Output Models for Strategy Permissioning Engine

These models define the permission state that downstream engines must respect.
No strategy implementation or trade generation occurs here.
"""

from dataclasses import dataclass, field
from enum import Enum


class StrategyType(Enum):
    """
    MVP strategy types supported by the permissioning engine.
    
    Each strategy has different risk characteristics and regime suitability.
    """
    
    IRON_CONDOR = "iron_condor"
    """
    Short premium, neutral strategy.
    Best in: HIGH_IV + RANGE_BOUND + NORMAL event risk.
    Avoid in: LOW_IV, trending markets, or pre-event periods.
    """
    
    BROKEN_WING_BUTTERFLY = "broken_wing_butterfly"
    """
    Short premium with directional bias and reduced upside risk.
    Best in: HIGH_IV + RANGE_BOUND with slight directional lean.
    Avoid in: LOW_IV, strong trends, or pre-event periods.
    """
    
    CALENDAR_DIAGONAL = "calendar_diagonal"
    """
    Long vega, time spread strategy.
    Best in: LOW_IV (anticipating IV expansion) or stable environments.
    Avoid in: STRESSED_IV or rapidly declining IV.
    """
    
    DIRECTIONAL_DEBIT_SPREAD = "directional_debit_spread"
    """
    Defined-risk directional strategy (vertical debit spread).
    Best in: TRENDING markets with clear direction.
    Works across IV regimes with proper sizing.
    """


@dataclass(frozen=True)
class StrategyConstraints:
    """
    Risk constraints for a specific strategy type.
    
    All percentages are expressed as decimals (0.01 = 1%).
    """
    
    max_risk_per_trade_pct: float
    """Maximum risk per individual trade as percentage of portfolio (typically 0.01-0.02)."""
    
    max_concurrent_trades: int
    """Maximum number of concurrent open positions for this strategy."""
    
    max_alloc_pct: float
    """Maximum capital allocation to this strategy bucket as percentage of portfolio."""
    
    notes: tuple[str, ...] = field(default_factory=tuple)
    """Human-auditable reasons for these constraints."""
    
    def __post_init__(self) -> None:
        if not 0.0 <= self.max_risk_per_trade_pct <= 1.0:
            raise ValueError(
                f"max_risk_per_trade_pct must be 0-1, got {self.max_risk_per_trade_pct}"
            )
        if self.max_concurrent_trades < 0:
            raise ValueError(
                f"max_concurrent_trades must be >= 0, got {self.max_concurrent_trades}"
            )
        if not 0.0 <= self.max_alloc_pct <= 1.0:
            raise ValueError(
                f"max_alloc_pct must be 0-1, got {self.max_alloc_pct}"
            )
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "max_risk_per_trade_pct": self.max_risk_per_trade_pct,
            "max_concurrent_trades": self.max_concurrent_trades,
            "max_alloc_pct": self.max_alloc_pct,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class PortfolioRiskCaps:
    """
    Portfolio-level risk caps that apply across all strategies.
    
    These are the hard limits that the portfolio risk manager must enforce.
    """
    
    max_total_risk_pct: float
    """Maximum total portfolio risk as percentage (typically 0.06-0.08)."""
    
    max_short_premium_risk_pct: float
    """Maximum risk allocated to short premium strategies (IC, BWB)."""
    
    max_long_premium_risk_pct: float
    """Maximum risk allocated to long premium strategies (Calendar, Debit)."""
    
    def __post_init__(self) -> None:
        for name, value in [
            ("max_total_risk_pct", self.max_total_risk_pct),
            ("max_short_premium_risk_pct", self.max_short_premium_risk_pct),
            ("max_long_premium_risk_pct", self.max_long_premium_risk_pct),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be 0-1, got {value}")
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "max_total_risk_pct": self.max_total_risk_pct,
            "max_short_premium_risk_pct": self.max_short_premium_risk_pct,
            "max_long_premium_risk_pct": self.max_long_premium_risk_pct,
        }


@dataclass(frozen=True)
class PermissionDiagnostics:
    """
    Diagnostic information for permission decisions.
    
    Captures the reasoning chain for auditability and debugging.
    """
    
    matrix_key: str
    """Regime combination key used for matrix lookup (e.g., 'HIGH_IV + RANGE_BOUND + NORMAL')."""
    
    reasons: tuple[str, ...]
    """Human-readable reasons for permission decisions."""
    
    blocked_due_to_event_risk: bool
    """Whether any strategies were blocked due to event risk."""
    
    confidence_gate_applied: bool
    """Whether confidence gate reduced allocations."""
    
    regime_summary: dict = field(default_factory=dict)
    """Summary of input regime state for reference."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "matrix_key": self.matrix_key,
            "reasons": list(self.reasons),
            "blocked_due_to_event_risk": self.blocked_due_to_event_risk,
            "confidence_gate_applied": self.confidence_gate_applied,
            "regime_summary": self.regime_summary,
        }


@dataclass(frozen=True)
class PermissionState:
    """
    Complete permission state output from the Strategy Permissioning Engine.
    
    This is the authoritative output that downstream engines must respect.
    It specifies which strategies are allowed and under what constraints.
    """
    
    allowed: dict[StrategyType, bool]
    """Map of strategy type to whether it is allowed."""
    
    constraints: dict[StrategyType, StrategyConstraints]
    """Map of strategy type to its risk constraints."""
    
    portfolio_risk_caps: PortfolioRiskCaps
    """Portfolio-level risk caps."""
    
    diagnostics: PermissionDiagnostics
    """Diagnostic information for auditability."""
    
    def __post_init__(self) -> None:
        # Ensure all strategy types have entries
        for strategy in StrategyType:
            if strategy not in self.allowed:
                raise ValueError(f"Missing allowed entry for {strategy}")
            if strategy not in self.constraints:
                raise ValueError(f"Missing constraints entry for {strategy}")
    
    def is_allowed(self, strategy: StrategyType) -> bool:
        """Check if a strategy is allowed."""
        return self.allowed[strategy]
    
    def get_constraints(self, strategy: StrategyType) -> StrategyConstraints:
        """Get constraints for a strategy."""
        return self.constraints[strategy]
    
    @property
    def allowed_strategies(self) -> list[StrategyType]:
        """List of currently allowed strategies."""
        return [s for s, allowed in self.allowed.items() if allowed]
    
    @property
    def blocked_strategies(self) -> list[StrategyType]:
        """List of currently blocked strategies."""
        return [s for s, allowed in self.allowed.items() if not allowed]
    
    def to_dict(self) -> dict:
        """Serialize to dictionary for logging/storage."""
        return {
            "allowed": {s.value: v for s, v in self.allowed.items()},
            "constraints": {s.value: c.to_dict() for s, c in self.constraints.items()},
            "portfolio_risk_caps": self.portfolio_risk_caps.to_dict(),
            "diagnostics": self.diagnostics.to_dict(),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            "=== Permission State Summary ===",
            f"Matrix Key: {self.diagnostics.matrix_key}",
            "",
            "Allowed Strategies:",
        ]
        
        for strategy in StrategyType:
            status = "✓ ALLOWED" if self.allowed[strategy] else "✗ BLOCKED"
            lines.append(f"  {strategy.value}: {status}")
            if self.allowed[strategy]:
                c = self.constraints[strategy]
                lines.append(f"    - Max risk/trade: {c.max_risk_per_trade_pct:.1%}")
                lines.append(f"    - Max concurrent: {c.max_concurrent_trades}")
                lines.append(f"    - Max allocation: {c.max_alloc_pct:.1%}")
        
        lines.extend([
            "",
            "Portfolio Risk Caps:",
            f"  - Total risk: {self.portfolio_risk_caps.max_total_risk_pct:.1%}",
            f"  - Short premium: {self.portfolio_risk_caps.max_short_premium_risk_pct:.1%}",
            f"  - Long premium: {self.portfolio_risk_caps.max_long_premium_risk_pct:.1%}",
            "",
            "Diagnostics:",
            f"  - Event risk blocking: {self.diagnostics.blocked_due_to_event_risk}",
            f"  - Confidence gate applied: {self.diagnostics.confidence_gate_applied}",
        ])
        
        if self.diagnostics.reasons:
            lines.append("  - Reasons:")
            for reason in self.diagnostics.reasons:
                lines.append(f"      • {reason}")
        
        return "\n".join(lines)
