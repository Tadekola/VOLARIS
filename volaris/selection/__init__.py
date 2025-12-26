"""
VOLARIS Scoring & Selection Engine

Evaluates StrategyCandidate objects, scores them based on regime alignment,
risk fit, and other factors, then returns Top N recommendations.
"""

from .models import (
    ScoreBreakdown,
    TradeRecommendation,
    TopNRecommendations,
)
from .config import SelectionConfig, DEFAULT_SELECTION_CONFIG
from .engine import select_top_trades

__all__ = [
    # Models
    "ScoreBreakdown",
    "TradeRecommendation",
    "TopNRecommendations",
    # Config
    "SelectionConfig",
    "DEFAULT_SELECTION_CONFIG",
    # Engine
    "select_top_trades",
]
