"""
Regime Detection Engine

Authoritative classification of market conditions.
Downstream strategy engines must obey its outputs.
"""

from .models import (
    VolatilityRegime,
    TrendRegime,
    EventRisk,
    ConfidenceBreakdown,
    RegimeDiagnostics,
    RegimeState,
)
from .engine import detect_regime

__all__ = [
    "VolatilityRegime",
    "TrendRegime",
    "EventRisk",
    "ConfidenceBreakdown",
    "RegimeDiagnostics",
    "RegimeState",
    "detect_regime",
]
