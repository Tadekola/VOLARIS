"""
Iron Condor Strategy Engine

Generates institutional-grade Iron Condor candidates from option chain data.
"""

from .models import (
    OptionType,
    OptionLeg,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
    UnderlyingSnapshot,
    OptionQuote,
    OptionChainSnapshot,
)
from .config import IronCondorConfig, DEFAULT_IC_CONFIG
from .engine import generate_iron_condor_candidates

__all__ = [
    # Models
    "OptionType",
    "OptionLeg",
    "GreeksSnapshot",
    "StrategyCandidate",
    "StrategyDiagnostics",
    "UnderlyingSnapshot",
    "OptionQuote",
    "OptionChainSnapshot",
    # Config
    "IronCondorConfig",
    "DEFAULT_IC_CONFIG",
    # Engine
    "generate_iron_condor_candidates",
]
