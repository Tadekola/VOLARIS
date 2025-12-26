"""
UI Models

Lightweight dataclasses for UI state.
These are display-only models - they do not affect trading logic.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Dict, Optional, Any


@dataclass
class UIConfig:
    """UI configuration (display settings only)."""
    
    outputs_dir: str = "outputs"
    """Directory containing VOLARIS output files."""
    
    data_dir: str = "data"
    """Directory containing data files (open positions)."""
    
    auto_refresh: bool = False
    """Auto-refresh disabled by default."""


@dataclass
class RegimeDisplay:
    """Regime information for display."""
    
    vol_regime: str = "unknown"
    trend_regime: str = "unknown"
    event_risk: str = "unknown"
    confidence: float = 0.0


@dataclass
class ConfidenceDisplay:
    """Data confidence information for display."""
    
    level: str = "UNKNOWN"
    score: float = 0.0
    providers_active: int = 0
    providers_total: int = 0
    warnings: List[str] = field(default_factory=list)
    blocking_issues: List[str] = field(default_factory=list)
    is_missing: bool = True  # True if confidence data not in output (pre-validation runs)
    providers_list: List[str] = field(default_factory=list)  # Names of contributing providers


@dataclass
class RecommendationDisplay:
    """Single recommendation for display."""
    
    rank: int = 0
    strategy_type: str = ""
    underlying: str = ""
    score: float = 0.0
    max_loss: float = 0.0
    max_profit: float = 0.0
    dte: int = 0
    contracts: int = 0
    is_approved: bool = False
    ticket_id: str = ""
    risk_pct: float = 0.0  # Risk as % of equity


@dataclass
class TicketDisplay:
    """Trade ticket for display."""
    
    ticket_id: str = ""
    underlying: str = ""
    strategy: str = ""
    expiration: str = ""
    dte: int = 0
    legs: List[Dict[str, Any]] = field(default_factory=list)
    target_price: float = 0.0
    price_type: str = "debit"
    max_profit: float = 0.0
    max_loss: float = 0.0
    pop_estimate: str = ""
    management_plan: List[str] = field(default_factory=list)
    raw_text: str = ""


@dataclass
class ManagementDisplay:
    """Management decision for display."""
    
    position_id: str = ""
    action: str = ""
    urgency: str = ""
    notes: List[str] = field(default_factory=list)
    pnl_pct: float = 0.0
    days_held: int = 0


@dataclass
class PositionDisplay:
    """Open position for display."""
    
    position_id: str = ""
    symbol: str = ""
    strategy: str = ""
    entry_date: str = ""
    current_pnl: float = 0.0
    max_loss: float = 0.0
    delta: float = 0.0
    theta: float = 0.0
    vega: float = 0.0


@dataclass
class PortfolioDisplay:
    """Portfolio summary for display."""
    
    total_positions: int = 0
    total_risk: float = 0.0
    risk_pct: float = 0.0
    equity: float = 0.0
    by_strategy: Dict[str, int] = field(default_factory=dict)
    by_underlying: Dict[str, float] = field(default_factory=dict)
    total_delta: float = 0.0
    total_theta: float = 0.0
    total_vega: float = 0.0
    concentration_warnings: List[str] = field(default_factory=list)
    positions: List[PositionDisplay] = field(default_factory=list)


@dataclass
class RunSummary:
    """Summary of a VOLARIS run for display."""
    
    run_date: date = field(default_factory=date.today)
    timestamp: Optional[datetime] = None
    providers: str = ""
    symbols: List[str] = field(default_factory=list)
    equity: float = 0.0
    
    # Regime
    regime: RegimeDisplay = field(default_factory=RegimeDisplay)
    
    # Confidence
    confidence: ConfidenceDisplay = field(default_factory=ConfidenceDisplay)
    
    # Results
    total_candidates: int = 0
    approved_count: int = 0
    rejected_summary: str = ""
    
    # Recommendations
    recommendations: List[RecommendationDisplay] = field(default_factory=list)
    
    # Tickets
    tickets: List[TicketDisplay] = field(default_factory=list)
    
    # Management
    management_decisions: List[ManagementDisplay] = field(default_factory=list)
    
    # Files
    has_recommendations: bool = False
    has_tickets: bool = False
    has_management: bool = False
    
    # Errors
    errors: List[str] = field(default_factory=list)


@dataclass
class HistoryEntry:
    """Single history entry for charts."""
    
    run_date: date = field(default_factory=date.today)
    candidates: int = 0
    approved: int = 0
    confidence: float = 0.0
    providers: str = ""
