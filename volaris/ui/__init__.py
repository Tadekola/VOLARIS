"""
VOLARIS Professional Desk UI

A read-only dashboard for visualizing VOLARIS outputs.
This UI is a GLASS COCKPIT - it displays data but does not
modify trading logic or execute trades.

Usage:
    streamlit run volaris/ui/app.py
"""

from .models import UIConfig, RunSummary, TicketDisplay, ManagementDisplay
from .loader import OutputLoader

__all__ = [
    "UIConfig",
    "RunSummary",
    "TicketDisplay",
    "ManagementDisplay",
    "OutputLoader",
]
