"""
Trade Ticket Builder

Builds TradeTicket objects from VOLARIS outputs.
"""

from datetime import datetime
from typing import Optional

from volaris.strategies.iron_condor.models import StrategyCandidate, OptionLeg, LegSide, OptionType
from volaris.sizing.models import SizedTradeIntent
from volaris.selection.models import TradeRecommendation

from .models import (
    TradeTicket,
    TicketLeg,
    PriceGuidance,
    RiskSummary,
    ManagementPlan,
    TicketContext,
    LegAction,
    OptionSide,
    generate_ticket_id,
)
from .config import TicketConfig, DEFAULT_TICKET_CONFIG


def _convert_leg(leg: OptionLeg, contracts: int) -> TicketLeg:
    """Convert a StrategyCandidate leg to a TicketLeg."""
    action = LegAction.SELL if leg.side == LegSide.SHORT else LegAction.BUY
    option_type = OptionSide.CALL if leg.option.option_type == OptionType.CALL else OptionSide.PUT
    
    return TicketLeg(
        action=action,
        quantity=contracts,
        option_type=option_type,
        strike=leg.option.strike,
        expiration=leg.option.expiration,
    )


def _calculate_price_guidance(
    candidate: StrategyCandidate,
    config: TicketConfig,
) -> PriceGuidance:
    """Calculate price guidance from candidate."""
    # Determine if credit or debit based on legs
    total_credit = 0.0
    total_debit = 0.0
    
    for leg in candidate.legs:
        mid = leg.option.mid
        if leg.side == LegSide.SHORT:
            total_credit += mid
        else:
            total_debit += mid
    
    net_price = total_credit - total_debit
    is_credit = net_price > 0
    
    # Apply haircut
    if is_credit:
        haircut = config.haircuts.credit_haircut_pct
        conservative = net_price * (1 - haircut)
    else:
        haircut = config.haircuts.debit_haircut_pct
        conservative = abs(net_price) * (1 + haircut)
    
    return PriceGuidance(
        target_limit=abs(net_price),
        mid_price=abs(net_price),
        conservative_limit=abs(conservative),
        is_credit=is_credit,
        haircut_pct=haircut,
    )


def _build_risk_summary(
    candidate: StrategyCandidate,
    sized_intent: SizedTradeIntent,
) -> RiskSummary:
    """Build risk summary from candidate and sizing."""
    return RiskSummary(
        max_profit=candidate.max_profit * sized_intent.contracts * 100,
        max_loss=sized_intent.total_max_loss,
        breakeven_low=candidate.breakeven_low,
        breakeven_high=candidate.breakeven_high,
        pop_estimate=candidate.probability_of_profit,
        contracts=sized_intent.contracts,
    )


def _build_management_plan(
    strategy_type: str,
    config: TicketConfig,
) -> ManagementPlan:
    """Build management plan based on strategy type."""
    mgmt = config.management
    
    if strategy_type in ("iron_condor", "broken_wing_butterfly"):
        profit_target = f"Close at {mgmt.credit_profit_target_pct:.0%} of max profit"
        loss_cut = f"Exit if loss reaches {mgmt.credit_loss_cut_pct:.0%} of max loss"
        time_exit = f"Close or roll at {mgmt.credit_min_dte} DTE"
    elif strategy_type == "directional_debit_spread":
        profit_target = f"Close at {mgmt.debit_profit_target_pct:.0%} of max profit"
        loss_cut = f"Exit if loss reaches {mgmt.debit_loss_cut_pct:.0%} of max loss"
        time_exit = f"Close at {mgmt.debit_min_dte} DTE if not profitable"
    elif strategy_type == "calendar_diagonal":
        profit_target = "Close when mark exceeds entry by 25%"
        loss_cut = f"Exit if loss reaches {mgmt.credit_loss_cut_pct:.0%} of max loss"
        time_exit = f"Close before front leg reaches {mgmt.calendar_front_min_dte} DTE"
    else:
        profit_target = "Close at 50% of max profit"
        loss_cut = "Exit if loss reaches 75% of max loss"
        time_exit = "Close or roll at 7 DTE"
    
    return ManagementPlan(
        profit_target_rule=profit_target,
        loss_cut_rule=loss_cut,
        time_exit_rule=time_exit,
    )


def _build_context(
    recommendation: TradeRecommendation,
    sized_intent: SizedTradeIntent,
) -> TicketContext:
    """Build context from recommendation and sizing."""
    # Extract regime info from diagnostics
    regime_summary = "Unknown regime"
    confidence = 0.8
    
    # Get warnings from recommendation
    warnings = list(recommendation.warnings)
    
    # Add sizing warnings
    if sized_intent.diagnostics.portfolio_cap_binding:
        warnings.append("Limited by portfolio risk cap")
    if sized_intent.diagnostics.bucket_cap_binding:
        warnings.append("Limited by strategy bucket cap")
    if sized_intent.diagnostics.confidence_reduction_applied:
        warnings.append("Sizing reduced due to low confidence")
    
    sizing_summary = (
        f"{sized_intent.contracts} contracts, "
        f"{sized_intent.percent_of_equity:.1%} of equity"
    )
    
    return TicketContext(
        regime_summary=regime_summary,
        confidence=confidence,
        selection_score=recommendation.total_score,
        score_breakdown=recommendation.score_breakdown.to_dict(),
        sizing_summary=sizing_summary,
        warnings=tuple(warnings),
    )


def build_ticket(
    recommendation: TradeRecommendation,
    config: TicketConfig = DEFAULT_TICKET_CONFIG,
    regime_summary: Optional[str] = None,
    confidence: Optional[float] = None,
) -> Optional[TradeTicket]:
    """
    Build a TradeTicket from a TradeRecommendation.
    
    Args:
        recommendation: Approved trade recommendation from Phase 6
        config: Ticket configuration
        regime_summary: Optional regime summary string
        confidence: Optional confidence level
    
    Returns:
        TradeTicket if recommendation is approved, None otherwise
    """
    if not recommendation.is_approved:
        return None
    
    candidate = recommendation.candidate
    sized_intent = recommendation.sizing_result
    
    # Generate timestamp and ticket ID
    timestamp = datetime.now()
    ticket_id = generate_ticket_id(
        candidate.underlying,
        candidate.strategy_type,
        candidate.expiration,
        timestamp,
    )
    
    # Convert legs
    ticket_legs = tuple(
        _convert_leg(leg, sized_intent.contracts)
        for leg in candidate.legs
    )
    
    # If no legs from candidate, create placeholder
    if not ticket_legs:
        # Create synthetic legs based on strategy type for demo
        ticket_legs = ()
    
    # Build price guidance
    if candidate.legs:
        price_guidance = _calculate_price_guidance(candidate, config)
    else:
        # Default for candidates without legs
        is_credit = candidate.strategy_type in ("iron_condor", "broken_wing_butterfly")
        price = candidate.max_profit / (sized_intent.contracts * 100) if is_credit else candidate.max_loss / (sized_intent.contracts * 100)
        haircut = config.haircuts.credit_haircut_pct if is_credit else config.haircuts.debit_haircut_pct
        price_guidance = PriceGuidance(
            target_limit=price,
            mid_price=price,
            conservative_limit=price * (1 - haircut) if is_credit else price * (1 + haircut),
            is_credit=is_credit,
            haircut_pct=haircut,
        )
    
    # Build risk summary
    risk_summary = _build_risk_summary(candidate, sized_intent)
    
    # Build management plan
    management_plan = _build_management_plan(candidate.strategy_type, config)
    
    # Build context
    context = _build_context(recommendation, sized_intent)
    
    # Override regime info if provided
    if regime_summary or confidence:
        context = TicketContext(
            regime_summary=regime_summary or context.regime_summary,
            confidence=confidence or context.confidence,
            selection_score=context.selection_score,
            score_breakdown=context.score_breakdown,
            sizing_summary=context.sizing_summary,
            warnings=context.warnings,
        )
    
    return TradeTicket(
        ticket_id=ticket_id,
        generated_at=timestamp,
        underlying=candidate.underlying,
        strategy_type=candidate.strategy_type,
        expiration=candidate.expiration,
        legs=ticket_legs,
        price_guidance=price_guidance,
        risk_summary=risk_summary,
        management_plan=management_plan,
        context=context,
    )


def build_tickets(
    recommendations: list[TradeRecommendation],
    config: TicketConfig = DEFAULT_TICKET_CONFIG,
    regime_summary: Optional[str] = None,
    confidence: Optional[float] = None,
) -> list[TradeTicket]:
    """
    Build TradeTickets from a list of recommendations.
    
    Returns only tickets for approved recommendations.
    """
    tickets = []
    
    for rec in recommendations:
        ticket = build_ticket(rec, config, regime_summary, confidence)
        if ticket:
            tickets.append(ticket)
    
    return tickets
