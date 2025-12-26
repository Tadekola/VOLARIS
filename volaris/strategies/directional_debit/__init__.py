"""
Directional Debit Spread Strategy Engine

Generates institutional-grade directional debit spread candidates.
Bull call spreads for TRENDING_UP, bear put spreads for TRENDING_DOWN.
Defined-risk strategies with capped loss equal to debit paid.
"""

from .config import DirectionalDebitConfig, DEFAULT_DD_CONFIG, SpreadDirection
from .engine import generate_directional_debit_candidates

__all__ = [
    # Config
    "DirectionalDebitConfig",
    "DEFAULT_DD_CONFIG",
    "SpreadDirection",
    # Engine
    "generate_directional_debit_candidates",
]
