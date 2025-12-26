"""
Models for Scoring & Selection Engine

Defines score breakdowns, trade recommendations, and top N results.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Union

from volaris.strategies.iron_condor.models import StrategyCandidate
from volaris.sizing.models import SizedTradeIntent, SizingRejection


@dataclass(frozen=True)
class ScoreBreakdown:
    """
    Detailed breakdown of a candidate's score.
    
    All component scores are 0-100 before weighting.
    """
    
    regime_alignment: float
    """How well strategy aligns with current regime (0-100)."""
    
    risk_budget_fit: float
    """How well trade fits remaining risk capacity (0-100)."""
    
    return_on_risk: float
    """Score based on max_profit / max_loss ratio (0-100)."""
    
    diversification: float
    """Score based on portfolio diversification benefit (0-100)."""
    
    liquidity: float
    """Score based on bid-ask spreads if available (0-100)."""
    
    event_risk_penalty: float
    """Penalty for elevated event risk (0 = no penalty, negative = penalty)."""
    
    concentration_penalty: float
    """Penalty for underlying concentration (0 = no penalty, negative = penalty)."""
    
    vega_concentration_penalty: float
    """Penalty for adding same-sign vega (0 = no penalty, negative = penalty)."""
    
    @property
    def total_penalties(self) -> float:
        """Sum of all penalties."""
        return (
            self.event_risk_penalty +
            self.concentration_penalty +
            self.vega_concentration_penalty
        )
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "regime_alignment": round(self.regime_alignment, 1),
            "risk_budget_fit": round(self.risk_budget_fit, 1),
            "return_on_risk": round(self.return_on_risk, 1),
            "diversification": round(self.diversification, 1),
            "liquidity": round(self.liquidity, 1),
            "event_risk_penalty": round(self.event_risk_penalty, 1),
            "concentration_penalty": round(self.concentration_penalty, 1),
            "vega_concentration_penalty": round(self.vega_concentration_penalty, 1),
            "total_penalties": round(self.total_penalties, 1),
        }


@dataclass
class TradeRecommendation:
    """
    A scored and sized trade recommendation.
    
    Contains the original candidate, sizing result, scores, and audit trail.
    """
    
    candidate: StrategyCandidate
    """The original strategy candidate."""
    
    sizing_result: Union[SizedTradeIntent, SizingRejection]
    """Result from sizing engine (approved or rejected)."""
    
    total_score: float
    """Final weighted score (0-100)."""
    
    score_breakdown: ScoreBreakdown
    """Detailed score breakdown."""
    
    reasons: tuple[str, ...]
    """Human-readable audit trail of why this score was given."""
    
    warnings: tuple[str, ...]
    """Any warnings about this recommendation."""
    
    rank: int = 0
    """Rank in the top N list (1 = best)."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When the recommendation was generated."""
    
    @property
    def is_approved(self) -> bool:
        """Whether this recommendation was approved for trading."""
        return isinstance(self.sizing_result, SizedTradeIntent)
    
    @property
    def strategy_type(self) -> str:
        """Strategy type from the candidate."""
        return self.candidate.strategy_type
    
    @property
    def underlying(self) -> str:
        """Underlying symbol from the candidate."""
        return self.candidate.underlying
    
    @property
    def contracts(self) -> int:
        """Number of contracts if approved, else 0."""
        if self.is_approved:
            return self.sizing_result.contracts
        return 0
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "rank": self.rank,
            "strategy_type": self.strategy_type,
            "underlying": self.underlying,
            "is_approved": self.is_approved,
            "total_score": round(self.total_score, 1),
            "contracts": self.contracts,
            "score_breakdown": self.score_breakdown.to_dict(),
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        status = "APPROVED" if self.is_approved else "REJECTED"
        lines = [
            f"=== RANK #{self.rank}: {self.strategy_type.upper()} ({status}) ===",
            f"Underlying: {self.underlying}",
            f"Total Score: {self.total_score:.1f}/100",
        ]
        
        if self.is_approved:
            lines.append(f"Contracts: {self.contracts}")
            lines.append(f"Max Loss: ${self.sizing_result.total_max_loss:.2f}")
        
        lines.append("")
        lines.append("Score Breakdown:")
        lines.append(f"  Regime Alignment: {self.score_breakdown.regime_alignment:.1f}")
        lines.append(f"  Risk Budget Fit: {self.score_breakdown.risk_budget_fit:.1f}")
        lines.append(f"  Return on Risk: {self.score_breakdown.return_on_risk:.1f}")
        lines.append(f"  Diversification: {self.score_breakdown.diversification:.1f}")
        lines.append(f"  Liquidity: {self.score_breakdown.liquidity:.1f}")
        
        if self.score_breakdown.total_penalties < 0:
            lines.append(f"  Penalties: {self.score_breakdown.total_penalties:.1f}")
        
        if self.warnings:
            lines.append("")
            lines.append("Warnings:")
            for w in self.warnings:
                lines.append(f"  - {w}")
        
        return "\n".join(lines)


@dataclass
class TopNRecommendations:
    """
    Container for top N trade recommendations.
    
    Includes approved recommendations, rejection summary, and portfolio context.
    """
    
    recommendations: tuple[TradeRecommendation, ...]
    """Ranked recommendations (best first)."""
    
    rejected_summary: dict[str, int]
    """Count of rejections by reason."""
    
    total_candidates_evaluated: int
    """Total number of candidates that were evaluated."""
    
    portfolio_risk_before: float
    """Portfolio risk before any recommendations."""
    
    portfolio_risk_after: float
    """Portfolio risk if all recommendations are executed."""
    
    portfolio_capacity_remaining: float
    """Remaining risk capacity after recommendations."""
    
    timestamp: datetime = field(default_factory=datetime.now)
    """When recommendations were generated."""
    
    @property
    def approved_count(self) -> int:
        """Number of approved recommendations."""
        return sum(1 for r in self.recommendations if r.is_approved)
    
    @property
    def total_recommended_risk(self) -> float:
        """Total risk of all approved recommendations."""
        return sum(
            r.sizing_result.total_max_loss
            for r in self.recommendations
            if r.is_approved
        )
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "recommendations": [r.to_dict() for r in self.recommendations],
            "rejected_summary": self.rejected_summary,
            "total_candidates_evaluated": self.total_candidates_evaluated,
            "approved_count": self.approved_count,
            "total_recommended_risk": round(self.total_recommended_risk, 2),
            "portfolio_risk_before": round(self.portfolio_risk_before, 2),
            "portfolio_risk_after": round(self.portfolio_risk_after, 2),
            "portfolio_capacity_remaining": round(self.portfolio_capacity_remaining, 2),
        }
    
    def summary(self) -> str:
        """Generate human-readable summary."""
        lines = [
            "=" * 50,
            "TOP TRADE RECOMMENDATIONS",
            "=" * 50,
            "",
            f"Candidates Evaluated: {self.total_candidates_evaluated}",
            f"Approved: {self.approved_count}",
            f"Total Recommended Risk: ${self.total_recommended_risk:,.2f}",
            "",
            f"Portfolio Risk Before: ${self.portfolio_risk_before:,.2f}",
            f"Portfolio Risk After: ${self.portfolio_risk_after:,.2f}",
            f"Capacity Remaining: ${self.portfolio_capacity_remaining:,.2f}",
        ]
        
        if self.rejected_summary:
            lines.append("")
            lines.append("Rejections:")
            for reason, count in self.rejected_summary.items():
                lines.append(f"  {reason}: {count}")
        
        lines.append("")
        lines.append("-" * 50)
        
        for rec in self.recommendations:
            lines.append(rec.summary())
            lines.append("-" * 50)
        
        return "\n".join(lines)
