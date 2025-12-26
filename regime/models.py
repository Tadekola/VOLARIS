"""
Output Models for Regime Detection Engine

These are the authoritative regime classifications that downstream
engines must respect. No strategies are implemented here.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class VolatilityRegime(Enum):
    """
    Volatility regime classification based on IV metrics.
    
    Determines the suitability of premium-selling vs premium-buying strategies.
    """
    
    LOW_IV = "low_iv"
    """
    IV Rank/Percentile in lower range.
    Premium is cheap — favor debit strategies, avoid credit strategies.
    """
    
    NORMAL_IV = "normal_iv"
    """
    IV Rank/Percentile in typical range.
    Balanced approach — most strategies viable with proper sizing.
    """
    
    HIGH_IV = "high_iv"
    """
    IV Rank/Percentile elevated.
    Premium is rich — credit strategies favored, but with caution.
    """
    
    STRESSED_IV = "stressed_iv"
    """
    Extreme IV with backwardated term structure.
    Defensive posture — reduce size, widen strikes, or stand aside.
    """


class TrendRegime(Enum):
    """
    Trend/market structure classification based on price action.
    
    Determines directional bias and strategy selection.
    """
    
    RANGE_BOUND = "range_bound"
    """
    Price oscillating within defined range.
    Favor neutral strategies (iron condors, butterflies).
    """
    
    TRENDING_UP = "trending_up"
    """
    Established uptrend with higher highs/lows.
    Favor bullish directional or bullish-biased neutral strategies.
    """
    
    TRENDING_DOWN = "trending_down"
    """
    Established downtrend with lower highs/lows.
    Favor bearish directional or defensive strategies.
    """
    
    TRANSITION = "transition"
    """
    Regime change in progress — unclear direction.
    Reduce exposure, wait for confirmation.
    """


class EventRisk(Enum):
    """
    Event risk classification based on macro calendar.
    
    Determines whether short premium exposure should be reduced.
    """
    
    NORMAL = "normal"
    """
    No significant events imminent.
    Standard position sizing allowed.
    """
    
    ELEVATED = "elevated"
    """
    Notable events approaching.
    Reduce short premium size, consider hedges.
    """
    
    AVOID_SHORT_PREMIUM = "avoid_short_premium"
    """
    High-impact event imminent (FOMC, CPI, NFP).
    No new short premium positions until event passes.
    """


@dataclass(frozen=True)
class ConfidenceBreakdown:
    """
    Component-level confidence scores.
    
    Each classifier produces its own confidence, and these are combined
    using config-driven weights to produce overall confidence.
    """
    
    vol_confidence: float
    trend_confidence: float
    event_confidence: float
    overall_confidence: float
    weights_used: dict[str, float]
    
    def __post_init__(self) -> None:
        for name, value in [
            ("vol_confidence", self.vol_confidence),
            ("trend_confidence", self.trend_confidence),
            ("event_confidence", self.event_confidence),
            ("overall_confidence", self.overall_confidence),
        ]:
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "vol": self.vol_confidence,
            "trend": self.trend_confidence,
            "event": self.event_confidence,
            "overall": self.overall_confidence,
            "weights": self.weights_used,
        }


@dataclass(frozen=True)
class RegimeDiagnostics:
    """
    Diagnostic information from regime detection.
    
    Captures inputs summary, computed metrics, and classification reasoning
    for auditability and debugging.
    """
    
    # Input summary
    inputs_summary: dict[str, any]
    
    # Computed metrics from each classifier
    volatility_metrics: dict[str, any]
    trend_metrics: dict[str, any]
    event_metrics: dict[str, any]
    
    # Classification reasoning
    volatility_reasoning: str
    trend_reasoning: str
    event_reasoning: str
    
    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "inputs_summary": self.inputs_summary,
            "computed_metrics": {
                "volatility": self.volatility_metrics,
                "trend": self.trend_metrics,
                "event": self.event_metrics,
            },
            "reasoning": {
                "volatility": self.volatility_reasoning,
                "trend": self.trend_reasoning,
                "event": self.event_reasoning,
            },
        }


@dataclass(frozen=True)
class RegimeState:
    """
    Complete regime classification output.
    
    This is the authoritative output of the Regime Detection Engine.
    All downstream systems must respect these classifications.
    """
    
    symbol: str
    timestamp: datetime
    vol_regime: VolatilityRegime
    trend_regime: TrendRegime
    event_risk: EventRisk
    risk_multipliers: dict[str, float]
    confidence: ConfidenceBreakdown
    diagnostics: RegimeDiagnostics
    
    def __post_init__(self) -> None:
        required_multipliers = {"vol", "trend", "event", "overall"}
        missing = required_multipliers - set(self.risk_multipliers.keys())
        if missing:
            raise ValueError(f"Missing required risk_multipliers: {missing}")
        
        for key, value in self.risk_multipliers.items():
            if not 0.0 <= value <= 1.0:
                raise ValueError(
                    f"risk_multiplier '{key}' must be between 0 and 1, got {value}"
                )
    
    @property
    def overall_confidence(self) -> float:
        """Overall confidence score."""
        return self.confidence.overall_confidence
    
    @property
    def overall_risk_multiplier(self) -> float:
        """
        Combined risk multiplier for position sizing.
        
        This is the product of individual multipliers, capped at 1.0.
        A lower value means smaller positions.
        """
        return self.risk_multipliers["overall"]
    
    @property
    def allows_short_premium(self) -> bool:
        """Whether short premium strategies are permitted."""
        return self.event_risk != EventRisk.AVOID_SHORT_PREMIUM
    
    @property
    def is_high_stress(self) -> bool:
        """Whether market is in a stressed state requiring defensive posture."""
        return (
            self.vol_regime == VolatilityRegime.STRESSED_IV
            or self.overall_risk_multiplier < 0.5
        )
    
    def to_dict(self) -> dict:
        """Serialize to dictionary for logging/storage."""
        return {
            "symbol": self.symbol,
            "timestamp": self.timestamp.isoformat(),
            "vol_regime": self.vol_regime.value,
            "trend_regime": self.trend_regime.value,
            "event_risk": self.event_risk.value,
            "risk_multipliers": self.risk_multipliers,
            "confidence": self.confidence.to_dict(),
            "diagnostics": self.diagnostics.to_dict(),
        }
