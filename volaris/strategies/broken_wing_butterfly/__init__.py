"""
Broken-Wing Butterfly Strategy Engine

Generates institutional-grade BWB candidates from option chain data.
BWBs are asymmetric butterflies designed for small credit or near-zero cost
with defined risk on both sides.
"""

from .config import BWBConfig, DEFAULT_BWB_CONFIG
from .engine import generate_bwb_candidates

__all__ = [
    # Config
    "BWBConfig",
    "DEFAULT_BWB_CONFIG",
    # Engine
    "generate_bwb_candidates",
]
