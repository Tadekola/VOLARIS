"""
Strategy Permissioning Engine

Translates RegimeState from Phase 1 into enforceable strategy permissions
and risk budget constraints for downstream engines.
"""

from .models import (
    StrategyType,
    StrategyConstraints,
    PortfolioRiskCaps,
    PermissionState,
    PermissionDiagnostics,
)
from .config import (
    PermissionConfig,
    StrategyDefaultCaps,
    PortfolioDefaultCaps,
    ConfidenceGateConfig,
    MatrixEntry,
    PERMISSION_MATRIX,
    DEFAULT_CONFIG,
)
from .engine import (
    permission_from_regime,
    is_strategy_allowed,
    get_allowed_strategies,
)
from .matrix import (
    build_matrix_key,
    build_display_key,
    lookup_matrix_entry,
)


__all__ = [
    # Models
    "StrategyType",
    "StrategyConstraints",
    "PortfolioRiskCaps",
    "PermissionState",
    "PermissionDiagnostics",
    # Config
    "PermissionConfig",
    "StrategyDefaultCaps",
    "PortfolioDefaultCaps",
    "ConfidenceGateConfig",
    "MatrixEntry",
    "PERMISSION_MATRIX",
    "DEFAULT_CONFIG",
    # Engine
    "permission_from_regime",
    "is_strategy_allowed",
    "get_allowed_strategies",
    # Matrix utilities
    "build_matrix_key",
    "build_display_key",
    "lookup_matrix_entry",
]
