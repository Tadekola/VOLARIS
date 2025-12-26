"""
VOLARIS Trade Ticket System

Generates broker-neutral trade tickets from VOLARIS outputs.
Provides text/markdown rendering and CSV export for manual execution.

NOTE: This module does NOT submit orders. User executes manually.
"""

from .models import (
    TicketLeg,
    PriceGuidance,
    RiskSummary,
    ManagementPlan,
    TicketContext,
    TradeTicket,
)
from .config import TicketConfig, DEFAULT_TICKET_CONFIG
from .builder import build_ticket, build_tickets
from .exporters import render_ticket_text, export_tickets_csv

__all__ = [
    # Models
    "TicketLeg",
    "PriceGuidance",
    "RiskSummary",
    "ManagementPlan",
    "TicketContext",
    "TradeTicket",
    # Config
    "TicketConfig",
    "DEFAULT_TICKET_CONFIG",
    # Builder
    "build_ticket",
    "build_tickets",
    # Exporters
    "render_ticket_text",
    "export_tickets_csv",
]
