"""
Trade Ticket Exporters

Renders tickets to text/markdown and exports to CSV.
"""

import csv
from io import StringIO
from typing import Union, TextIO
from pathlib import Path

from .models import TradeTicket, TicketLeg
from .config import TicketConfig, DEFAULT_TICKET_CONFIG


def _center_text(text: str, width: int) -> str:
    """Center text within width."""
    return text.center(width)


def _header_line(width: int, char: str = "=") -> str:
    """Generate a header line."""
    return char * width


def _section_header(title: str, width: int) -> str:
    """Generate a section header."""
    lines = [
        "-" * width,
        _center_text(title, width),
        "-" * width,
    ]
    return "\n".join(lines)


def render_ticket_text(
    ticket: TradeTicket,
    config: TicketConfig = DEFAULT_TICKET_CONFIG,
) -> str:
    """
    Render a trade ticket to human-readable text.
    
    Designed to be copy/paste friendly for manual order entry.
    """
    w = config.formatting.line_width
    lines = []
    
    # Header
    lines.append(_header_line(w))
    lines.append(_center_text(f"TRADE TICKET: {ticket.ticket_id}", w))
    lines.append(_header_line(w))
    
    # Basic info
    if config.formatting.include_timestamps:
        lines.append(f"Generated: {ticket.generated_at.strftime('%Y-%m-%d %H:%M:%S')} UTC")
    lines.append(f"Underlying: {ticket.underlying}")
    lines.append(f"Strategy: {ticket.strategy_type.upper()}")
    lines.append(f"Expiration: {ticket.expiration} ({ticket.days_to_expiration} DTE)")
    if ticket.far_expiration:
        far_dte = (ticket.far_expiration - ticket.expiration).days
        lines.append(f"Far Expiration: {ticket.far_expiration} (+{far_dte} days)")
    lines.append("")
    
    # Enter Order section
    lines.append(_section_header("ENTER ORDER", w))
    
    if ticket.legs:
        # Table header
        lines.append(f"  {'Action':<8} {'Qty':>4}   {'Type':<5}  {'Strike':>8}   {'Expiration':<12}")
        lines.append(f"  {'------':<8} {'---':>4}   {'----':<5}  {'------':>8}   {'----------':<12}")
        
        # Legs
        for leg in ticket.legs:
            lines.append(
                f"  {leg.action.value:<8} {leg.quantity:>4}   {leg.option_type.value:<5}  "
                f"${leg.strike:>7.2f}   {leg.expiration}"
            )
    else:
        lines.append("  (No leg details available - refer to strategy construction)")
    
    lines.append("")
    
    # Price Guidance section
    lines.append(_section_header("PRICE GUIDANCE", w))
    
    pg = ticket.price_guidance
    price_type = "credit" if pg.is_credit else "debit"
    
    lines.append(f"  Target Limit:       ${pg.target_limit:.2f} {price_type} (mid-market)")
    lines.append(f"  Conservative Limit: ${pg.conservative_limit:.2f} {price_type} ({pg.haircut_pct:.0%} haircut)")
    lines.append("")
    lines.append("  [!] These are GUIDANCE prices only. Verify with live quotes.")
    lines.append("")
    
    # Risk Summary section
    lines.append(_section_header("RISK SUMMARY", w))
    
    rs = ticket.risk_summary
    lines.append(f"  Max Profit:    ${rs.max_profit:,.2f}")
    lines.append(f"  Max Loss:      ${rs.max_loss:,.2f}")
    lines.append(f"  Breakevens:    ${rs.breakeven_low:.2f} - ${rs.breakeven_high:.2f}")
    if rs.pop_estimate:
        lines.append(f"  POP Estimate:  ~{rs.pop_estimate:.0%} (approximation)")
    lines.append("")
    
    # Management Plan section
    lines.append(_section_header("MANAGEMENT PLAN", w))
    
    mp = ticket.management_plan
    lines.append(f"  - Take Profit: {mp.profit_target_rule}")
    lines.append(f"  - Cut Loss: {mp.loss_cut_rule}")
    lines.append(f"  - Time Exit: {mp.time_exit_rule}")
    
    for note in mp.additional_notes:
        lines.append(f"  - {note}")
    
    lines.append("")
    
    # Context section
    if config.formatting.include_context:
        lines.append(_section_header("CONTEXT", w))
        
        ctx = ticket.context
        lines.append(f"  Regime: {ctx.regime_summary} (Confidence: {ctx.confidence:.0%})")
        lines.append(f"  Selection Score: {ctx.selection_score:.1f}/100")
        lines.append(f"  Sizing: {ctx.sizing_summary}")
        
        if config.formatting.include_warnings and ctx.warnings:
            lines.append("")
            lines.append("  Warnings:")
            for warning in ctx.warnings:
                lines.append(f"    [!] {warning}")
        elif config.formatting.include_warnings:
            lines.append("")
            lines.append("  Warnings:")
            lines.append("    (none)")
        
        lines.append("")
    
    # Footer
    lines.append(_header_line(w))
    
    return "\n".join(lines)


def export_tickets_csv(
    tickets: list[TradeTicket],
    path_or_buffer: Union[str, Path, TextIO, None] = None,
) -> str:
    """
    Export tickets to CSV format.
    
    Args:
        tickets: List of TradeTickets to export
        path_or_buffer: File path, file object, or None to return string
    
    Returns:
        CSV string if path_or_buffer is None, otherwise empty string
    """
    if not tickets:
        return ""
    
    # CSV columns
    fieldnames = [
        "ticket_id",
        "underlying",
        "strategy_type",
        "expiration",
        "legs_json",
        "contracts",
        "target_limit",
        "max_loss",
        "max_profit",
        "breakevens",
        "pop_estimate",
        "regime",
        "confidence",
        "score",
        "created_at",
    ]
    
    # Determine output target
    if path_or_buffer is None:
        output = StringIO()
        return_string = True
    elif isinstance(path_or_buffer, (str, Path)):
        output = open(path_or_buffer, 'w', newline='', encoding='utf-8')
        return_string = False
    else:
        output = path_or_buffer
        return_string = False
    
    try:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        
        for ticket in tickets:
            row = ticket.to_csv_row()
            writer.writerow(row)
        
        if return_string:
            return output.getvalue()
        
        return ""
    
    finally:
        if isinstance(path_or_buffer, (str, Path)):
            output.close()


def render_tickets_summary(
    tickets: list[TradeTicket],
    config: TicketConfig = DEFAULT_TICKET_CONFIG,
) -> str:
    """
    Render a summary of multiple tickets.
    """
    if not tickets:
        return "No tickets to display."
    
    w = config.formatting.line_width
    lines = []
    
    lines.append(_header_line(w))
    lines.append(_center_text(f"TRADE TICKETS SUMMARY ({len(tickets)} tickets)", w))
    lines.append(_header_line(w))
    lines.append("")
    
    total_risk = sum(t.risk_summary.max_loss for t in tickets)
    total_profit = sum(t.risk_summary.max_profit for t in tickets)
    total_contracts = sum(t.contracts for t in tickets)
    
    lines.append(f"Total Tickets: {len(tickets)}")
    lines.append(f"Total Contracts: {total_contracts}")
    lines.append(f"Total Max Risk: ${total_risk:,.2f}")
    lines.append(f"Total Max Profit: ${total_profit:,.2f}")
    lines.append("")
    
    lines.append(_section_header("TICKETS", w))
    
    for i, ticket in enumerate(tickets, 1):
        lines.append(f"  {i}. [{ticket.ticket_id}]")
        lines.append(f"     {ticket.strategy_type.upper()} on {ticket.underlying}")
        lines.append(f"     {ticket.contracts} contracts, Max Loss: ${ticket.risk_summary.max_loss:,.2f}")
        lines.append("")
    
    lines.append(_header_line(w))
    
    return "\n".join(lines)
