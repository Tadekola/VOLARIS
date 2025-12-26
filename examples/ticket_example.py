"""
Trade Ticket System Example

Demonstrates building trade tickets from VOLARIS outputs,
rendering them to text, and exporting to CSV.
"""

import sys
import os

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from datetime import date, datetime, timedelta
from io import StringIO

from regime.models import (
    RegimeState,
    VolatilityRegime,
    TrendRegime,
    EventRisk,
    ConfidenceBreakdown,
    RegimeDiagnostics,
)
from volaris.permissions import permission_from_regime
from volaris.strategies.iron_condor.models import (
    OptionType,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
    OptionLeg,
    OptionQuote,
    LegSide,
)
from volaris.sizing.models import SizedTradeIntent, SizingDiagnostics
from volaris.selection.models import TradeRecommendation, ScoreBreakdown
from volaris.tickets import (
    build_ticket,
    build_tickets,
    render_ticket_text,
    export_tickets_csv,
    DEFAULT_TICKET_CONFIG,
)
from volaris.tickets.exporters import render_tickets_summary


def make_iron_condor_candidate() -> StrategyCandidate:
    """Create a realistic iron condor candidate with legs."""
    expiration = date.today() + timedelta(days=45)
    
    # Create option quotes for legs
    short_put = OptionQuote(
        symbol="SPY260208P00435000",
        underlying="SPY",
        option_type=OptionType.PUT,
        strike=435.0,
        expiration=expiration,
        bid=1.20,
        ask=1.30,
        last=1.25,
        volume=500,
        open_interest=2000,
        implied_volatility=0.18,
        greeks=GreeksSnapshot(delta=-0.15, gamma=0.01, theta=-0.05, vega=0.10),
    )
    
    long_put = OptionQuote(
        symbol="SPY260208P00430000",
        underlying="SPY",
        option_type=OptionType.PUT,
        strike=430.0,
        expiration=expiration,
        bid=0.80,
        ask=0.90,
        last=0.85,
        volume=300,
        open_interest=1500,
        implied_volatility=0.19,
        greeks=GreeksSnapshot(delta=-0.10, gamma=0.008, theta=-0.04, vega=0.08),
    )
    
    short_call = OptionQuote(
        symbol="SPY260208C00465000",
        underlying="SPY",
        option_type=OptionType.CALL,
        strike=465.0,
        expiration=expiration,
        bid=1.15,
        ask=1.25,
        last=1.20,
        volume=400,
        open_interest=1800,
        implied_volatility=0.17,
        greeks=GreeksSnapshot(delta=0.15, gamma=0.01, theta=-0.05, vega=0.09),
    )
    
    long_call = OptionQuote(
        symbol="SPY260208C00470000",
        underlying="SPY",
        option_type=OptionType.CALL,
        strike=470.0,
        expiration=expiration,
        bid=0.75,
        ask=0.85,
        last=0.80,
        volume=250,
        open_interest=1200,
        implied_volatility=0.18,
        greeks=GreeksSnapshot(delta=0.10, gamma=0.008, theta=-0.04, vega=0.07),
    )
    
    legs = (
        OptionLeg(option=short_put, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=long_put, side=LegSide.LONG, quantity=1),
        OptionLeg(option=short_call, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=long_call, side=LegSide.LONG, quantity=1),
    )
    
    diagnostics = StrategyDiagnostics(
        construction_method="delta_targeted",
        short_put_selection="15 delta put at $435",
        short_call_selection="15 delta call at $465",
        wing_width_rationale="5-point wings for defined risk",
        regime_adjustments=(),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type="iron_condor",
        underlying="SPY",
        expiration=expiration,
        legs=legs,
        max_profit=1.80,  # Net credit
        max_loss=3.20,    # Width - credit
        breakeven_low=433.20,
        breakeven_high=466.80,
        probability_of_profit=0.68,
        greeks=GreeksSnapshot(delta=0.0, gamma=0.0, theta=0.10, vega=-0.05),
        diagnostics=diagnostics,
    )


def make_sized_intent(candidate: StrategyCandidate, contracts: int = 3) -> SizedTradeIntent:
    """Create a sized trade intent."""
    diagnostics = SizingDiagnostics(
        base_risk_pct=0.015,
        adjusted_risk_pct=0.015,
        allowed_risk_dollars=1500.0,
        per_contract_risk=candidate.max_loss * 100,
        raw_contracts=3.2,
        regime_adjustment_applied=False,
        regime_multiplier=1.0,
        confidence_reduction_applied=False,
        portfolio_cap_binding=False,
        bucket_cap_binding=False,
        warnings=(),
    )
    
    return SizedTradeIntent(
        strategy_type=candidate.strategy_type,
        candidate_id=f"{candidate.underlying}_{candidate.strategy_type}_{candidate.expiration}",
        underlying=candidate.underlying,
        contracts=contracts,
        per_contract_max_loss=candidate.max_loss * 100,
        total_max_loss=contracts * candidate.max_loss * 100,
        percent_of_equity=0.015,
        risk_bucket=candidate.strategy_type,
        diagnostics=diagnostics,
    )


def make_recommendation(candidate: StrategyCandidate, sized: SizedTradeIntent) -> TradeRecommendation:
    """Create a trade recommendation."""
    breakdown = ScoreBreakdown(
        regime_alignment=100.0,
        risk_budget_fit=80.0,
        return_on_risk=75.0,
        diversification=70.0,
        liquidity=85.0,
        event_risk_penalty=0.0,
        concentration_penalty=0.0,
        vega_concentration_penalty=0.0,
    )
    
    return TradeRecommendation(
        candidate=candidate,
        sizing_result=sized,
        total_score=82.5,
        score_breakdown=breakdown,
        reasons=(
            "Regime: Ideal HIGH_IV + RANGE_BOUND for iron condor",
            "RoR: Good 0.56x return on risk",
            "Liquidity: Excellent 2% average spread",
        ),
        warnings=(),
        rank=1,
    )


def print_separator():
    print("\n" + "=" * 80 + "\n")


def main():
    print("=" * 80)
    print("VOLARIS Trade Ticket System -- Examples")
    print("=" * 80)
    
    # Example 1: Build a ticket from a recommendation
    print_separator()
    print("EXAMPLE 1: Build Ticket from Recommendation")
    print("-" * 50)
    
    candidate = make_iron_condor_candidate()
    sized = make_sized_intent(candidate, contracts=3)
    recommendation = make_recommendation(candidate, sized)
    
    ticket = build_ticket(
        recommendation,
        regime_summary="HIGH_IV + RANGE_BOUND",
        confidence=0.82,
    )
    
    print(f"\nTicket ID: {ticket.ticket_id}")
    print(f"Strategy: {ticket.strategy_type.upper()}")
    print(f"Underlying: {ticket.underlying}")
    print(f"Expiration: {ticket.expiration} ({ticket.days_to_expiration} DTE)")
    print(f"Contracts: {ticket.contracts}")
    print(f"Legs: {ticket.total_legs}")
    
    # Example 2: Render ticket to text
    print_separator()
    print("EXAMPLE 2: Rendered Ticket (Copy/Paste Ready)")
    print("-" * 50)
    
    ticket_text = render_ticket_text(ticket)
    print(ticket_text)
    
    # Example 3: Multiple tickets
    print_separator()
    print("EXAMPLE 3: Multiple Tickets Summary")
    print("-" * 50)
    
    # Create additional recommendations
    candidates = [
        make_iron_condor_candidate(),
        make_iron_condor_candidate(),
    ]
    
    recommendations = [
        make_recommendation(c, make_sized_intent(c, contracts=2 + i))
        for i, c in enumerate(candidates)
    ]
    
    tickets = build_tickets(
        recommendations,
        regime_summary="HIGH_IV + RANGE_BOUND",
        confidence=0.80,
    )
    
    summary = render_tickets_summary(tickets)
    print(summary)
    
    # Example 4: CSV Export
    print_separator()
    print("EXAMPLE 4: CSV Export")
    print("-" * 50)
    
    csv_output = export_tickets_csv(tickets)
    
    print("\nCSV Output (first 500 chars):")
    print(csv_output[:500])
    if len(csv_output) > 500:
        print("...")
    
    # Example 5: Export to file
    print_separator()
    print("EXAMPLE 5: Export to File")
    print("-" * 50)
    
    # Export to StringIO (simulating file)
    buffer = StringIO()
    export_tickets_csv(tickets, buffer)
    
    buffer.seek(0)
    print(f"\nWrote {len(buffer.getvalue())} bytes to buffer")
    print("(In production, use a file path instead)")
    
    # Example 6: Ticket JSON serialization
    print_separator()
    print("EXAMPLE 6: JSON Serialization")
    print("-" * 50)
    
    import json
    
    ticket_dict = ticket.to_dict()
    json_str = json.dumps(ticket_dict, indent=2, default=str)
    
    print("\nTicket as JSON (truncated):")
    print(json_str[:800])
    if len(json_str) > 800:
        print("...")
    
    # Example 7: Management plan details
    print_separator()
    print("EXAMPLE 7: Management Plan Details")
    print("-" * 50)
    
    mp = ticket.management_plan
    print(f"\nProfit Target: {mp.profit_target_rule}")
    print(f"Loss Cut: {mp.loss_cut_rule}")
    print(f"Time Exit: {mp.time_exit_rule}")
    
    # Example 8: Price guidance
    print_separator()
    print("EXAMPLE 8: Price Guidance Details")
    print("-" * 50)
    
    pg = ticket.price_guidance
    price_type = "credit" if pg.is_credit else "debit"
    
    print(f"\nTarget Limit: ${pg.target_limit:.2f} {price_type}")
    print(f"Mid Price: ${pg.mid_price:.2f}")
    print(f"Conservative: ${pg.conservative_limit:.2f} ({pg.haircut_pct:.0%} haircut)")
    print(f"\nNote: These are GUIDANCE prices. Always verify with live quotes.")
    
    print_separator()
    print("Examples complete.")
    print("\nREMINDER: VOLARIS generates tickets for MANUAL execution only.")
    print("No orders are submitted automatically.")


if __name__ == "__main__":
    main()
