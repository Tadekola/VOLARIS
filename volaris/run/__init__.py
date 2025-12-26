"""
VOLARIS End-to-End Daily Runner

Orchestrates the complete VOLARIS pipeline:
- Market data pull
- Regime detection
- Strategy candidate generation
- Portfolio aggregation
- Trade selection and sizing
- Ticket generation
- Management evaluation

Usage:
    python -m volaris.run.cli
"""

from .config import RunnerConfig, load_config
from .runner import run_volaris_day, RunResult

__all__ = [
    "RunnerConfig",
    "load_config",
    "run_volaris_day",
    "RunResult",
]
