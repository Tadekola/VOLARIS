"""
VOLARIS Strategy Engines

Contains strategy-specific candidate generation engines.
Each strategy module generates candidates based on PermissionState and market data.
"""

from .iron_condor import (
    generate_iron_condor_candidates,
    IronCondorConfig,
    DEFAULT_IC_CONFIG,
)
from .broken_wing_butterfly import (
    generate_bwb_candidates,
    BWBConfig,
    DEFAULT_BWB_CONFIG,
)
from .calendar_diagonal import (
    generate_calendar_diagonal_candidates,
    CalendarDiagonalConfig,
    DEFAULT_CD_CONFIG,
)
from .directional_debit import (
    generate_directional_debit_candidates,
    DirectionalDebitConfig,
    DEFAULT_DD_CONFIG,
)

__all__ = [
    # Iron Condor
    "generate_iron_condor_candidates",
    "IronCondorConfig",
    "DEFAULT_IC_CONFIG",
    # Broken-Wing Butterfly
    "generate_bwb_candidates",
    "BWBConfig",
    "DEFAULT_BWB_CONFIG",
    # Calendar / Diagonal
    "generate_calendar_diagonal_candidates",
    "CalendarDiagonalConfig",
    "DEFAULT_CD_CONFIG",
    # Directional Debit
    "generate_directional_debit_candidates",
    "DirectionalDebitConfig",
    "DEFAULT_DD_CONFIG",
]
