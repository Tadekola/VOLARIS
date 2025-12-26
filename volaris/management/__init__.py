"""
VOLARIS Trade Management Engine

Evaluates open positions and recommends lifecycle actions
based on profit targets, loss limits, time decay, and regime conditions.
"""

from .models import (
    ManagementAction,
    Urgency,
    TradeManagementDecision,
    PositionMetrics,
)
from .config import ManagementConfig, DEFAULT_MANAGEMENT_CONFIG
from .engine import evaluate_position, evaluate_positions

__all__ = [
    # Models
    "ManagementAction",
    "Urgency",
    "TradeManagementDecision",
    "PositionMetrics",
    # Config
    "ManagementConfig",
    "DEFAULT_MANAGEMENT_CONFIG",
    # Engine
    "evaluate_position",
    "evaluate_positions",
]
