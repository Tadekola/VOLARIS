"""
Output Loader

Safe file discovery and parsing for VOLARIS outputs.
All parsing is defensive - missing fields return defaults, never crash.
"""

import json
import re
import csv
from datetime import date, datetime
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple

from .models import (
    UIConfig,
    RunSummary,
    RegimeDisplay,
    ConfidenceDisplay,
    RecommendationDisplay,
    TicketDisplay,
    ManagementDisplay,
    PositionDisplay,
    PortfolioDisplay,
    HistoryEntry,
)


class OutputLoader:
    """
    Safe loader for VOLARIS output files.
    
    All methods return empty/default structures on error.
    Never raises exceptions to callers.
    """
    
    DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    
    def __init__(self, config: Optional[UIConfig] = None):
        self.config = config or UIConfig()
        self._outputs_path = Path(self.config.outputs_dir)
        self._data_path = Path(self.config.data_dir)
    
    def get_available_dates(self) -> List[date]:
        """
        Get list of dates with available output files.
        
        Returns dates in descending order (newest first).
        """
        dates = set()
        
        if not self._outputs_path.exists():
            return []
        
        for f in self._outputs_path.glob("*_recommendations.json"):
            date_str = f.name.split("_")[0]
            if self.DATE_PATTERN.match(date_str):
                try:
                    d = date.fromisoformat(date_str)
                    dates.add(d)
                except ValueError:
                    continue
        
        return sorted(dates, reverse=True)
    
    def get_latest_date(self) -> Optional[date]:
        """Get the most recent run date, or None if no runs."""
        dates = self.get_available_dates()
        return dates[0] if dates else None
    
    def load_run_summary(self, run_date: date) -> RunSummary:
        """
        Load complete run summary for a date.
        
        Combines data from recommendations.json, tickets, and management.
        Returns empty RunSummary if files missing.
        """
        summary = RunSummary(run_date=run_date)
        
        # Load recommendations
        rec_data = self._load_json(f"{run_date.isoformat()}_recommendations.json")
        if rec_data:
            summary.has_recommendations = True
            summary = self._parse_recommendations(summary, rec_data)
        
        # Load tickets text
        tickets_text = self._load_text(f"{run_date.isoformat()}_tickets.txt")
        if tickets_text:
            summary.has_tickets = True
            summary.tickets = self._parse_tickets_text(tickets_text)
            
            # Enrich recommendations with ticket data (max_loss, max_profit, DTE)
            self._enrich_recommendations_from_tickets(summary)
        
        # Load management
        mgmt_data = self._load_json(f"{run_date.isoformat()}_management.json")
        if mgmt_data:
            summary.has_management = True
            summary.management_decisions = self._parse_management(mgmt_data)
        
        return summary
    
    def load_portfolio(self) -> PortfolioDisplay:
        """
        Load portfolio from open positions file.
        
        Returns empty PortfolioDisplay if file missing.
        """
        portfolio = PortfolioDisplay()
        
        # Try multiple possible locations
        positions_paths = [
            self._data_path / "open_positions.json",
            Path("data/open_positions.json"),
            Path("open_positions.json"),
        ]
        
        positions_data = None
        for path in positions_paths:
            if path.exists():
                try:
                    with open(path, "r") as f:
                        positions_data = json.load(f)
                    break
                except (json.JSONDecodeError, IOError):
                    continue
        
        if not positions_data:
            return portfolio
        
        # Parse positions
        positions = positions_data if isinstance(positions_data, list) else positions_data.get("positions", [])
        
        for pos in positions:
            display_pos = PositionDisplay(
                position_id=str(pos.get("position_id", pos.get("id", ""))),
                symbol=str(pos.get("symbol", pos.get("underlying", ""))),
                strategy=str(pos.get("strategy_type", pos.get("strategy", ""))),
                entry_date=str(pos.get("entry_date", "")),
                current_pnl=float(pos.get("current_pnl", pos.get("unrealized_pnl", 0)) or 0),
                max_loss=float(pos.get("max_loss", 0) or 0),
                delta=float(pos.get("delta", pos.get("net_delta", 0)) or 0),
                theta=float(pos.get("theta", pos.get("net_theta", 0)) or 0),
                vega=float(pos.get("vega", pos.get("net_vega", 0)) or 0),
            )
            portfolio.positions.append(display_pos)
            
            # Aggregate by strategy
            strategy = display_pos.strategy or "unknown"
            portfolio.by_strategy[strategy] = portfolio.by_strategy.get(strategy, 0) + 1
            
            # Aggregate by underlying
            symbol = display_pos.symbol or "unknown"
            portfolio.by_underlying[symbol] = portfolio.by_underlying.get(symbol, 0) + abs(display_pos.max_loss)
            
            # Sum greeks
            portfolio.total_delta += display_pos.delta
            portfolio.total_theta += display_pos.theta
            portfolio.total_vega += display_pos.vega
            portfolio.total_risk += abs(display_pos.max_loss)
        
        portfolio.total_positions = len(portfolio.positions)
        
        # Check concentration warnings
        if portfolio.total_risk > 0:
            for symbol, risk in portfolio.by_underlying.items():
                pct = risk / portfolio.total_risk
                if pct > 0.5:
                    portfolio.concentration_warnings.append(
                        f"{symbol} > 50% of portfolio risk ({pct:.0%})"
                    )
        
        return portfolio
    
    def load_history(self, limit: int = 30) -> List[HistoryEntry]:
        """
        Load history entries for charting.
        
        Returns entries in chronological order (oldest first).
        """
        entries = []
        dates = self.get_available_dates()[:limit]
        
        for d in reversed(dates):  # Oldest first
            rec_data = self._load_json(f"{d.isoformat()}_recommendations.json")
            if rec_data:
                entry = HistoryEntry(
                    run_date=d,
                    candidates=int(rec_data.get("recommendations", {}).get("total_candidates_evaluated", 0)),
                    approved=int(rec_data.get("recommendations", {}).get("approved_count", 0)),
                    confidence=float(rec_data.get("regimes", {}).get("confidence", 0) or 0),
                    providers=str(rec_data.get("providers", "")),
                )
                entries.append(entry)
        
        return entries
    
    def get_tickets_csv_path(self, run_date: date) -> Optional[Path]:
        """Get path to tickets CSV if it exists."""
        path = self._outputs_path / f"{run_date.isoformat()}_tickets.csv"
        return path if path.exists() else None
    
    def get_tickets_txt_path(self, run_date: date) -> Optional[Path]:
        """Get path to tickets TXT if it exists."""
        path = self._outputs_path / f"{run_date.isoformat()}_tickets.txt"
        return path if path.exists() else None
    
    def get_recommendations_json_path(self, run_date: date) -> Optional[Path]:
        """Get path to recommendations JSON if it exists."""
        path = self._outputs_path / f"{run_date.isoformat()}_recommendations.json"
        return path if path.exists() else None
    
    # =========================================================================
    # Private helpers
    # =========================================================================
    
    def _load_json(self, filename: str) -> Optional[Dict[str, Any]]:
        """Safely load JSON file, return None on error."""
        path = self._outputs_path / filename
        if not path.exists():
            return None
        try:
            with open(path, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return None
    
    def _load_text(self, filename: str) -> Optional[str]:
        """Safely load text file, return None on error."""
        path = self._outputs_path / filename
        if not path.exists():
            return None
        try:
            with open(path, "r") as f:
                return f.read()
        except IOError:
            return None
    
    def _parse_recommendations(self, summary: RunSummary, data: Dict[str, Any]) -> RunSummary:
        """Parse recommendations JSON into RunSummary."""
        # Basic info
        summary.symbols = data.get("symbols", [])
        summary.equity = float(data.get("equity", 0) or 0)
        
        # Provider info - may be in top-level or in a providers/config section
        providers = data.get("providers", data.get("market_data_providers", ""))
        if isinstance(providers, list):
            summary.providers = ", ".join(providers)
        elif isinstance(providers, str) and providers:
            summary.providers = providers
        else:
            # Check for provider in config section
            config = data.get("config", data.get("run_config", {}))
            if config:
                prov = config.get("provider", config.get("providers", ""))
                if isinstance(prov, list):
                    summary.providers = ", ".join(prov)
                elif prov:
                    summary.providers = str(prov)
        
        # Parse regimes - handle both string and dict formats
        regimes = data.get("regimes", {})
        if regimes:
            first_symbol = summary.symbols[0] if summary.symbols else None
            if first_symbol and first_symbol in regimes:
                regime_val = regimes[first_symbol]
                if isinstance(regime_val, str):
                    # Simple string format: "normal_iv"
                    summary.regime.vol_regime = regime_val.upper()
                    summary.regime.trend_regime = "RANGE_BOUND"  # Default
                    summary.regime.event_risk = "NORMAL"  # Default
                    summary.regime.confidence = 0.75  # Default for legacy runs
                elif isinstance(regime_val, dict):
                    # Full dict format with all fields
                    summary.regime.vol_regime = str(regime_val.get("vol_regime", "unknown")).upper()
                    summary.regime.trend_regime = str(regime_val.get("trend_regime", "unknown")).upper()
                    summary.regime.event_risk = str(regime_val.get("event_risk", "normal")).upper()
                    summary.regime.confidence = float(regime_val.get("confidence", 0) or 0)
        
        # Parse confidence data (Phase 8.6 validation layer)
        confidence_data = data.get("confidence", data.get("validation", {}))
        if confidence_data and isinstance(confidence_data, dict):
            # Confidence data exists
            summary.confidence.is_missing = False
            summary.confidence.level = str(confidence_data.get("level", confidence_data.get("confidence_level", "MEDIUM"))).upper()
            summary.confidence.score = float(confidence_data.get("score", confidence_data.get("confidence_score", 0.75)) or 0)
            summary.confidence.providers_active = int(confidence_data.get("providers_active", confidence_data.get("contributing_providers", 0)))
            summary.confidence.providers_total = int(confidence_data.get("providers_total", confidence_data.get("total_providers", 0)))
            summary.confidence.providers_list = confidence_data.get("providers", confidence_data.get("provider_names", []))
            summary.confidence.warnings = confidence_data.get("warnings", [])
            summary.confidence.blocking_issues = confidence_data.get("blocking_issues", confidence_data.get("errors", []))
        else:
            # No confidence data - mark as missing (pre-validation run)
            summary.confidence.is_missing = True
            summary.confidence.level = "N/A"
            summary.confidence.score = 0.0
        
        # Recommendations section
        rec_section = data.get("recommendations", {})
        summary.total_candidates = int(rec_section.get("total_candidates_evaluated", 0))
        summary.approved_count = int(rec_section.get("approved_count", 0))
        
        # Parse rejected_summary - can be dict or string
        rejected = rec_section.get("rejected_summary", "")
        if isinstance(rejected, dict):
            summary.rejected_summary = ", ".join(f"{k}: {v}" for k, v in rejected.items())
        else:
            summary.rejected_summary = str(rejected)
        
        # Parse individual recommendations
        recs = rec_section.get("recommendations", [])
        for rec in recs:
            display_rec = RecommendationDisplay(
                rank=int(rec.get("rank", 0)),
                strategy_type=str(rec.get("strategy_type", "")),
                underlying=str(rec.get("underlying", "")),
                score=float(rec.get("total_score", 0) or 0),
                contracts=int(rec.get("contracts", 0)),
                is_approved=bool(rec.get("is_approved", False)),
                ticket_id=str(rec.get("ticket_id", "")),
            )
            
            # Try to get sizing info
            sizing = rec.get("sizing_result", {})
            if sizing:
                display_rec.max_loss = float(sizing.get("total_max_loss", 0) or 0)
                display_rec.max_profit = float(sizing.get("total_max_profit", 0) or 0)
            
            # Try to get DTE
            display_rec.dte = int(rec.get("dte", 0))
            
            # Calculate risk % of equity
            if summary.equity > 0 and display_rec.max_loss > 0:
                display_rec.risk_pct = (display_rec.max_loss / summary.equity) * 100
            
            summary.recommendations.append(display_rec)
        
        return summary
    
    def _parse_tickets_text(self, text: str) -> List[TicketDisplay]:
        """Parse tickets text file into TicketDisplay objects."""
        tickets = []
        
        # Split by ticket delimiter
        ticket_blocks = text.split("=" * 40)
        
        current_ticket = None
        for block in ticket_blocks:
            block = block.strip()
            if not block:
                continue
            
            # Check for ticket header
            if "TRADE TICKET:" in block:
                if current_ticket:
                    tickets.append(current_ticket)
                
                current_ticket = TicketDisplay()
                current_ticket.raw_text = block
                
                # Extract all fields from this block
                self._parse_ticket_block(current_ticket, block)
            
            elif current_ticket:
                # Append to current ticket's raw text
                current_ticket.raw_text += "\n" + "=" * 40 + "\n" + block
                
                # Parse additional fields from this block too
                self._parse_ticket_block(current_ticket, block)
                
                # Parse additional sections
                if "Max Profit:" in block:
                    for line in block.split("\n"):
                        if "Max Profit:" in line:
                            try:
                                val = line.split("Max Profit:")[-1].strip()
                                val = val.replace("$", "").replace(",", "").split()[0]
                                current_ticket.max_profit = float(val)
                            except (ValueError, IndexError):
                                pass
                        if "Max Loss:" in line:
                            try:
                                val = line.split("Max Loss:")[-1].strip()
                                val = val.replace("$", "").replace(",", "").split()[0]
                                current_ticket.max_loss = float(val)
                            except (ValueError, IndexError):
                                pass
                
                if "Target Limit:" in block:
                    for line in block.split("\n"):
                        if "Target Limit:" in line:
                            try:
                                val = line.split("Target Limit:")[-1].strip()
                                val = val.replace("$", "").split()[0]
                                current_ticket.target_price = float(val)
                                if "debit" in line.lower():
                                    current_ticket.price_type = "debit"
                                elif "credit" in line.lower():
                                    current_ticket.price_type = "credit"
                            except (ValueError, IndexError):
                                pass
        
        # Don't forget the last ticket
        if current_ticket:
            tickets.append(current_ticket)
        
        return tickets
    
    def _parse_management(self, data: Dict[str, Any]) -> List[ManagementDisplay]:
        """Parse management JSON into ManagementDisplay objects."""
        decisions = []
        
        for dec in data.get("decisions", []):
            display_dec = ManagementDisplay(
                position_id=str(dec.get("position_id", "")),
                action=str(dec.get("action", "")).upper(),
                urgency=str(dec.get("urgency", "")).upper(),
                notes=dec.get("notes", []),
                pnl_pct=float(dec.get("current_pnl_pct", 0) or 0),
                days_held=int(dec.get("days_held", 0)),
            )
            decisions.append(display_dec)
        
        return decisions
    
    def _parse_ticket_block(self, ticket: TicketDisplay, block: str) -> None:
        """Parse a text block and extract ticket fields."""
        for line in block.split("\n"):
            line = line.strip()
            
            if "TRADE TICKET:" in line:
                ticket.ticket_id = line.split("TRADE TICKET:")[-1].strip()
            elif line.startswith("Underlying:"):
                ticket.underlying = line.split("Underlying:")[-1].strip()
            elif line.startswith("Strategy:"):
                ticket.strategy = line.split("Strategy:")[-1].strip()
            elif line.startswith("Expiration:"):
                exp_part = line.split("Expiration:")[-1].strip()
                ticket.expiration = exp_part.split("(")[0].strip()
                if "DTE" in exp_part:
                    try:
                        dte_str = exp_part.split("(")[1].split("DTE")[0].strip()
                        ticket.dte = int(dte_str)
                    except (IndexError, ValueError):
                        pass
            elif "Target Limit:" in line:
                try:
                    val = line.split("Target Limit:")[-1].strip()
                    val = val.replace("$", "").split()[0]
                    ticket.target_price = float(val)
                    if "debit" in line.lower():
                        ticket.price_type = "debit"
                    elif "credit" in line.lower():
                        ticket.price_type = "credit"
                except (ValueError, IndexError):
                    pass
            elif "Max Profit:" in line:
                try:
                    val = line.split("Max Profit:")[-1].strip()
                    val = val.replace("$", "").replace(",", "").split()[0]
                    ticket.max_profit = float(val)
                except (ValueError, IndexError):
                    pass
            elif "Max Loss:" in line:
                try:
                    val = line.split("Max Loss:")[-1].strip()
                    val = val.replace("$", "").replace(",", "").split()[0]
                    ticket.max_loss = float(val)
                except (ValueError, IndexError):
                    pass
    
    def _enrich_recommendations_from_tickets(self, summary: RunSummary) -> None:
        """
        Enrich recommendations with data from parsed tickets.
        
        Maps tickets to recommendations by underlying symbol and populates
        max_loss, max_profit, DTE, and risk_pct fields.
        """
        if not summary.tickets or not summary.recommendations:
            return
        
        # Build lookup by underlying symbol
        ticket_by_underlying: Dict[str, TicketDisplay] = {}
        for ticket in summary.tickets:
            if ticket.underlying:
                ticket_by_underlying[ticket.underlying] = ticket
        
        # Enrich each recommendation
        for rec in summary.recommendations:
            ticket = ticket_by_underlying.get(rec.underlying)
            if ticket:
                # Transfer values from ticket if recommendation doesn't have them
                if rec.max_loss == 0 and ticket.max_loss > 0:
                    rec.max_loss = ticket.max_loss
                if rec.max_profit == 0 and ticket.max_profit > 0:
                    rec.max_profit = ticket.max_profit
                if rec.dte == 0 and ticket.dte > 0:
                    rec.dte = ticket.dte
                
                # Recalculate risk % if we now have max_loss
                if summary.equity > 0 and rec.max_loss > 0:
                    rec.risk_pct = (rec.max_loss / summary.equity) * 100
