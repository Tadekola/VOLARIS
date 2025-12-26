"""
Models for Market Data Validation Layer

Defines validated snapshots, confidence levels, and validation issues.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional, Dict, Any

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)


class ConfidenceLevel(Enum):
    """
    Confidence level for validated market data.
    
    Determines how much trust VOLARIS places in the data.
    """
    
    HIGH = "high"
    """
    Score >= 80. Data is reliable and consistent across providers.
    Full position sizing allowed.
    """
    
    MEDIUM = "medium"
    """
    50 <= Score < 80. Data has minor inconsistencies or missing providers.
    Reduced position sizing recommended.
    """
    
    LOW = "low"
    """
    Score < 50. Data has significant issues or high divergence.
    Strongly reduced sizing or stand aside.
    """


class IssueSeverity(Enum):
    """Severity level for validation issues."""
    
    INFO = "info"
    """Informational only, no impact on confidence."""
    
    WARNING = "warning"
    """Reduces confidence but doesn't block usage."""
    
    BLOCKING = "blocking"
    """Prevents snapshot from being used entirely."""


@dataclass
class ValidationIssue:
    """
    A single validation issue detected during data validation.
    """
    
    code: str
    """Issue code (e.g., 'PRICE_DIVERGENCE', 'IV_OUT_OF_BOUNDS')."""
    
    severity: IssueSeverity
    """Severity level of the issue."""
    
    message: str
    """Human-readable description of the issue."""
    
    component: str
    """Which component produced this issue (price, volatility, chain, event)."""
    
    details: Dict[str, Any] = field(default_factory=dict)
    """Additional details about the issue."""
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "component": self.component,
            "details": self.details,
        }


@dataclass
class PriceValidationResult:
    """Result of price validation across providers."""
    
    is_valid: bool
    """Whether price data passed validation."""
    
    selected_price: Optional[float]
    """The reconciled spot price to use."""
    
    selected_provider: Optional[str]
    """Which provider's price was selected."""
    
    price_by_provider: Dict[str, float] = field(default_factory=dict)
    """Prices from each provider."""
    
    max_divergence_pct: float = 0.0
    """Maximum divergence between providers as percentage."""
    
    score_contribution: float = 0.0
    """Score contribution from price validation (0-35)."""
    
    issues: List[ValidationIssue] = field(default_factory=list)
    """Issues found during price validation."""


@dataclass
class VolatilityValidationResult:
    """Result of volatility validation across providers."""
    
    is_valid: bool
    """Whether volatility data passed validation."""
    
    selected_iv: Optional[float]
    """The reconciled IV to use."""
    
    selected_provider: Optional[str]
    """Which provider's volatility was selected."""
    
    iv_by_provider: Dict[str, float] = field(default_factory=dict)
    """IV from each provider."""
    
    iv_rank_valid: bool = True
    """Whether IV rank is present and valid."""
    
    score_contribution: float = 0.0
    """Score contribution from volatility validation (0-25)."""
    
    issues: List[ValidationIssue] = field(default_factory=list)
    """Issues found during volatility validation."""


@dataclass
class ChainValidationResult:
    """Result of option chain validation."""
    
    is_valid: bool
    """Whether chain data passed validation."""
    
    selected_provider: Optional[str]
    """Which provider's chain was selected."""
    
    strikes_monotonic: bool = True
    """Whether strikes are in monotonic order."""
    
    bid_ask_valid: bool = True
    """Whether all bid <= ask."""
    
    expirations_valid: bool = True
    """Whether expirations are in expected DTE range."""
    
    num_strikes: int = 0
    """Number of strikes in validated chain."""
    
    num_expirations: int = 0
    """Number of expirations in validated chain."""
    
    score_contribution: float = 0.0
    """Score contribution from chain validation (0-30)."""
    
    issues: List[ValidationIssue] = field(default_factory=list)
    """Issues found during chain validation."""


@dataclass
class ValidatedMarketSnapshot:
    """
    A fully validated, reconciled market data snapshot.
    
    This is the ONLY format VOLARIS decision engines should consume.
    Raw provider data must never reach engines directly.
    """
    
    symbol: str
    """Underlying symbol."""
    
    validation_timestamp: datetime
    """When validation was performed."""
    
    # Validated snapshots
    price_snapshot: Optional[PriceSnapshot]
    """Validated price snapshot (may be None if blocked)."""
    
    volatility_snapshot: Optional[VolatilitySnapshot]
    """Validated volatility snapshot (may be None if blocked)."""
    
    option_chain_snapshot: Optional[OptionChainSnapshot]
    """Validated option chain snapshot (may be None if blocked)."""
    
    event_snapshot: Optional[EventSnapshot]
    """Event snapshot (trusted source, not cross-validated)."""
    
    # Confidence
    confidence_level: ConfidenceLevel
    """Overall confidence level (HIGH, MEDIUM, LOW)."""
    
    confidence_score: float
    """Numeric confidence score (0-100)."""
    
    # Provider info
    contributing_providers: List[str] = field(default_factory=list)
    """List of providers that contributed valid data."""
    
    # Validation results
    price_validation: Optional[PriceValidationResult] = None
    """Detailed price validation results."""
    
    volatility_validation: Optional[VolatilityValidationResult] = None
    """Detailed volatility validation results."""
    
    chain_validation: Optional[ChainValidationResult] = None
    """Detailed chain validation results."""
    
    # Issues
    warnings: List[str] = field(default_factory=list)
    """Warning messages (non-blocking)."""
    
    blocking_issues: List[str] = field(default_factory=list)
    """Blocking issues that prevent usage."""
    
    all_issues: List[ValidationIssue] = field(default_factory=list)
    """All validation issues found."""
    
    @property
    def is_usable(self) -> bool:
        """Whether this snapshot can be used by decision engines."""
        return len(self.blocking_issues) == 0
    
    @property
    def has_warnings(self) -> bool:
        """Whether this snapshot has any warnings."""
        return len(self.warnings) > 0
    
    @property
    def is_high_confidence(self) -> bool:
        """Whether this snapshot has HIGH confidence."""
        return self.confidence_level == ConfidenceLevel.HIGH
    
    @property
    def is_low_confidence(self) -> bool:
        """Whether this snapshot has LOW confidence."""
        return self.confidence_level == ConfidenceLevel.LOW
    
    def get_score_breakdown(self) -> Dict[str, float]:
        """Get breakdown of confidence score by component."""
        breakdown = {}
        
        if self.price_validation:
            breakdown["price"] = self.price_validation.score_contribution
        
        if self.volatility_validation:
            breakdown["volatility"] = self.volatility_validation.score_contribution
        
        if self.chain_validation:
            breakdown["chain"] = self.chain_validation.score_contribution
        
        # Provider redundancy is computed separately
        breakdown["provider_redundancy"] = (
            self.confidence_score 
            - sum(breakdown.values())
        )
        
        return breakdown
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "symbol": self.symbol,
            "validation_timestamp": self.validation_timestamp.isoformat(),
            "confidence_level": self.confidence_level.value,
            "confidence_score": round(self.confidence_score, 1),
            "is_usable": self.is_usable,
            "contributing_providers": self.contributing_providers,
            "warnings": self.warnings,
            "blocking_issues": self.blocking_issues,
            "score_breakdown": self.get_score_breakdown(),
            "has_price": self.price_snapshot is not None,
            "has_volatility": self.volatility_snapshot is not None,
            "has_chain": self.option_chain_snapshot is not None,
            "has_events": self.event_snapshot is not None,
        }
    
    def summary(self) -> str:
        """Human-readable summary."""
        lines = [
            f"ValidatedMarketSnapshot: {self.symbol}",
            f"  Confidence: {self.confidence_level.value.upper()} ({self.confidence_score:.1f})",
            f"  Usable: {self.is_usable}",
            f"  Providers: {', '.join(self.contributing_providers)}",
        ]
        
        if self.warnings:
            lines.append(f"  Warnings: {len(self.warnings)}")
            for w in self.warnings[:3]:
                lines.append(f"    - {w}")
        
        if self.blocking_issues:
            lines.append(f"  BLOCKING: {len(self.blocking_issues)}")
            for b in self.blocking_issues:
                lines.append(f"    - {b}")
        
        return "\n".join(lines)
