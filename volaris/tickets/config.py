"""
Configuration for Trade Ticket System

Price haircuts, formatting options, and management plan defaults.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class PriceHaircutConfig:
    """Configuration for price haircuts."""
    
    credit_haircut_pct: float = 0.05
    """Haircut for credit strategies (reduce credit received)."""
    
    debit_haircut_pct: float = 0.05
    """Haircut for debit strategies (increase debit paid)."""
    
    wide_spread_extra_haircut: float = 0.02
    """Additional haircut for wide bid-ask spreads."""
    
    wide_spread_threshold: float = 0.10
    """Bid-ask spread % threshold for extra haircut."""


@dataclass(frozen=True)
class ManagementDefaults:
    """Default management plan rules by strategy type."""
    
    # Credit strategies (IC, BWB)
    credit_profit_target_pct: float = 0.50
    """Take profit at 50% of max profit."""
    
    credit_loss_cut_pct: float = 0.75
    """Cut loss at 75% of max loss."""
    
    credit_min_dte: int = 7
    """Close or roll at 7 DTE."""
    
    # Debit strategies
    debit_profit_target_pct: float = 0.80
    """Take profit at 80% of max profit."""
    
    debit_loss_cut_pct: float = 0.75
    """Cut loss at 75% of max loss."""
    
    debit_min_dte: int = 5
    """Close at 5 DTE if not profitable."""
    
    # Calendar/Diagonal
    calendar_front_min_dte: int = 5
    """Close before front leg reaches 5 DTE."""


@dataclass(frozen=True)
class FormattingConfig:
    """Configuration for ticket formatting."""
    
    line_width: int = 80
    """Width of formatted output."""
    
    include_timestamps: bool = True
    """Include timestamps in output."""
    
    include_warnings: bool = True
    """Include warnings section."""
    
    include_context: bool = True
    """Include context section."""


@dataclass(frozen=True)
class TicketConfig:
    """
    Complete configuration for Trade Ticket System.
    
    Single source of truth for all ticket parameters.
    """
    
    haircuts: PriceHaircutConfig = PriceHaircutConfig()
    management: ManagementDefaults = ManagementDefaults()
    formatting: FormattingConfig = FormattingConfig()


# Default configuration instance
DEFAULT_TICKET_CONFIG = TicketConfig()
