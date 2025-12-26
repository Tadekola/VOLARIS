"""
Calendar / Diagonal Strategy Engine

Generates institutional-grade Calendar and Diagonal spread candidates.
These are long-vega strategies that profit from IV expansion and time decay differential.
Best suited for LOW_IV environments or TRENDING markets with directional bias.
"""

from .config import CalendarDiagonalConfig, DEFAULT_CD_CONFIG, SpreadType
from .engine import generate_calendar_diagonal_candidates

__all__ = [
    # Config
    "CalendarDiagonalConfig",
    "DEFAULT_CD_CONFIG",
    "SpreadType",
    # Engine
    "generate_calendar_diagonal_candidates",
]
