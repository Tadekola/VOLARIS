"""
Broken-Wing Butterfly Builder

Pure construction logic for building BWB candidates.
No side effects — deterministic transformation of inputs to candidates.
"""

from datetime import date
from typing import Optional

from volaris.strategies.iron_condor.models import (
    OptionType,
    LegSide,
    OptionLeg,
    OptionQuote,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
    OptionChainSnapshot,
)
from .config import BWBConfig, BWBType, DEFAULT_BWB_CONFIG


def estimate_greeks(
    quote: OptionQuote,
    spot: float,
    dte: int,
) -> GreeksSnapshot:
    """
    Get or estimate greeks for an option.
    
    Uses provided greeks if available, otherwise returns approximate values.
    """
    if quote.greeks is not None:
        return quote.greeks
    
    # Simplified estimation
    moneyness = (spot - quote.strike) / spot
    
    if quote.option_type == OptionType.PUT:
        delta = -0.5 + moneyness * 3
        delta = max(-0.95, min(-0.05, delta))
    else:
        delta = 0.5 + moneyness * 3
        delta = max(0.05, min(0.95, delta))
    
    gamma = 0.03 * max(0.1, 1 - abs(moneyness) * 5)
    theta = -quote.mid * 0.02
    vega = 0.10 * max(0.2, 1 - abs(moneyness) * 3)
    
    return GreeksSnapshot(
        delta=delta,
        gamma=gamma,
        theta=theta,
        vega=vega,
        rho=0.0,
    )


def find_body_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    target_delta: float,
    config: BWBConfig,
) -> Optional[OptionQuote]:
    """
    Find the body (short) strike based on target delta.
    
    For Put BWB: find OTM put near target delta
    For Call BWB: find OTM call near target delta
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    if option_type == OptionType.PUT:
        options = chain.get_puts(expiration)
        # Filter to OTM puts
        options = [o for o in options if o.strike < spot]
        # Target delta is negative for puts
        target = -abs(target_delta)
    else:
        options = chain.get_calls(expiration)
        # Filter to OTM calls
        options = [o for o in options if o.strike > spot]
        target = abs(target_delta)
    
    if not options:
        return None
    
    # Find closest to target delta
    best_option = None
    best_delta_diff = float('inf')
    
    for opt in options:
        greeks = estimate_greeks(opt, spot, dte)
        delta_diff = abs(greeks.delta - target)
        
        if delta_diff < best_delta_diff:
            best_delta_diff = delta_diff
            best_option = opt
    
    # Check tolerance
    if best_delta_diff > config.strikes.delta_tolerance:
        return None
    
    return best_option


def find_wing_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    body_strike: float,
    width: float,
    direction: str,  # "above" or "below"
) -> Optional[OptionQuote]:
    """
    Find a wing strike at specified width from body.
    
    Args:
        chain: Option chain
        expiration: Target expiration
        option_type: PUT or CALL
        body_strike: The body (short) strike
        width: Desired width in dollars
        direction: "above" or "below" the body
    """
    if option_type == OptionType.PUT:
        options = chain.get_puts(expiration)
    else:
        options = chain.get_calls(expiration)
    
    if not options:
        return None
    
    if direction == "above":
        target_strike = body_strike + width
        valid = [o for o in options if o.strike >= target_strike]
        if not valid:
            valid = [o for o in options if o.strike > body_strike]
        if not valid:
            return None
        return min(valid, key=lambda o: o.strike)
    else:
        target_strike = body_strike - width
        valid = [o for o in options if o.strike <= target_strike]
        if not valid:
            valid = [o for o in options if o.strike < body_strike]
        if not valid:
            return None
        return max(valid, key=lambda o: o.strike)


def calculate_bwb_payoff(
    near_wing: OptionQuote,
    body: OptionQuote,
    broken_wing: OptionQuote,
    bwb_type: BWBType,
) -> dict:
    """
    Calculate BWB payoff characteristics.
    
    For Put BWB:
    - Long 1 put at near_wing (higher strike)
    - Short 2 puts at body (middle strike)
    - Long 1 put at broken_wing (lower strike, further away)
    
    Returns dict with max_profit, max_loss, net_cost, breakevens.
    """
    # Calculate net cost (positive = debit, negative = credit)
    # Long 1 near wing + Short 2 body + Long 1 broken wing
    net_cost = near_wing.mid - 2 * body.mid + broken_wing.mid
    
    if bwb_type == BWBType.PUT_BWB:
        # Near wing is above body, broken wing is below
        near_width = near_wing.strike - body.strike
        broken_width = body.strike - broken_wing.strike
        
        # Max profit at body strike = near_width - net_cost
        max_profit = near_width - net_cost
        
        # Max loss on upside (above near wing) = net_cost if debit, else 0
        max_loss_upside = max(0, net_cost)
        
        # Max loss on downside (below broken wing)
        # = broken_width - near_width + net_cost
        max_loss_downside = broken_width - near_width + net_cost
        
        # Use the larger max loss
        max_loss = max(max_loss_upside, max_loss_downside)
        
        # Breakevens
        # Upper breakeven: near_wing - net_cost (if debit)
        breakeven_upper = near_wing.strike - max(0, net_cost)
        
        # Lower breakeven: body - (near_width - net_cost) = body - max_profit
        breakeven_lower = body.strike - max_profit
        
    else:  # CALL_BWB
        # Near wing is below body, broken wing is above
        near_width = body.strike - near_wing.strike
        broken_width = broken_wing.strike - body.strike
        
        # Max profit at body strike = near_width - net_cost
        max_profit = near_width - net_cost
        
        # Max loss on downside (below near wing) = net_cost if debit, else 0
        max_loss_downside = max(0, net_cost)
        
        # Max loss on upside (above broken wing)
        max_loss_upside = broken_width - near_width + net_cost
        
        max_loss = max(max_loss_upside, max_loss_downside)
        
        breakeven_lower = near_wing.strike + max(0, net_cost)
        breakeven_upper = body.strike + max_profit
    
    return {
        "net_cost": net_cost,
        "max_profit": max_profit,
        "max_loss": max_loss,
        "max_loss_upside": max_loss_upside if bwb_type == BWBType.PUT_BWB else max_loss_upside,
        "max_loss_downside": max_loss_downside if bwb_type == BWBType.PUT_BWB else max_loss_downside,
        "breakeven_lower": breakeven_lower,
        "breakeven_upper": breakeven_upper,
        "near_width": near_width,
        "broken_width": broken_width,
    }


def estimate_bwb_pop(
    body: OptionQuote,
    near_wing: OptionQuote,
    broken_wing: OptionQuote,
    spot: float,
    dte: int,
    bwb_type: BWBType,
) -> float:
    """
    Estimate probability of profit for BWB.
    
    Uses delta-based approximation.
    BWB profits when underlying stays near body strike.
    """
    body_greeks = estimate_greeks(body, spot, dte)
    near_greeks = estimate_greeks(near_wing, spot, dte)
    broken_greeks = estimate_greeks(broken_wing, spot, dte)
    
    # Approximate POP based on probability of being between breakevens
    # Use delta difference as proxy
    if bwb_type == BWBType.PUT_BWB:
        # Probability of staying above lower breakeven and below upper
        pop = abs(near_greeks.delta) - abs(broken_greeks.delta)
    else:
        pop = abs(broken_greeks.delta) - abs(near_greeks.delta)
    
    # Adjust for typical BWB characteristics
    pop = 0.3 + pop * 0.5  # Scale to reasonable range
    
    return max(0.15, min(0.65, pop))


def validate_bwb_candidate(
    payoff: dict,
    net_cost: float,
    config: BWBConfig,
    iv_regime: str,
) -> tuple[bool, Optional[str]]:
    """
    Validate a BWB candidate against configuration rules.
    
    Returns:
        Tuple of (is_valid, rejection_reason)
    """
    # Check max debit
    max_debit = config.cost.max_debit
    if iv_regime == "stressed_iv":
        max_debit = config.cost.stressed_iv_max_debit
    
    if net_cost > max_debit:
        return (
            False,
            f"Net debit ${net_cost:.2f} exceeds maximum ${max_debit:.2f}"
        )
    
    # Check max profit
    if payoff["max_profit"] < config.validation.min_max_profit:
        return (
            False,
            f"Max profit ${payoff['max_profit']:.2f} below minimum "
            f"${config.validation.min_max_profit:.2f}"
        )
    
    # Check loss ratio
    if payoff["max_loss"] > 0 and payoff["max_profit"] > 0:
        loss_ratio = payoff["max_loss"] / payoff["max_profit"]
        if loss_ratio > config.validation.max_loss_ratio:
            return (
                False,
                f"Loss ratio {loss_ratio:.1f}x exceeds maximum "
                f"{config.validation.max_loss_ratio}x"
            )
    
    # Check wing geometry
    if payoff["near_width"] <= 0:
        return (False, "Invalid near wing width")
    
    if payoff["broken_width"] <= payoff["near_width"]:
        return (False, "Broken wing must be wider than near wing")
    
    return (True, None)


def build_put_bwb(
    chain: OptionChainSnapshot,
    expiration: date,
    iv_regime: str,
    config: BWBConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """
    Build a Put Broken-Wing Butterfly candidate.
    
    Structure:
    - Long 1 Put at near_wing (higher strike)
    - Short 2 Puts at body (middle strike)
    - Long 1 Put at broken_wing (lower strike, wider)
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    # Adjust body delta for regime
    body_delta = config.strikes.body_delta
    if iv_regime == "high_iv":
        body_delta += config.strikes.high_iv_body_delta_adjustment
    
    # Find body strike
    body = find_body_strike(
        chain, expiration, OptionType.PUT, body_delta, config
    )
    if body is None:
        return None
    
    # Calculate wing widths
    near_width = config.strikes.near_wing_width
    broken_multiplier = config.strikes.broken_wing_multiplier
    if iv_regime == "stressed_iv":
        broken_multiplier = config.strikes.stressed_iv_broken_wing_multiplier
    broken_width = near_width * broken_multiplier
    
    # Find wing strikes
    # Near wing is ABOVE body (higher strike put)
    near_wing = find_wing_strike(
        chain, expiration, OptionType.PUT,
        body.strike, near_width, "above"
    )
    
    # Broken wing is BELOW body (lower strike put, wider)
    broken_wing = find_wing_strike(
        chain, expiration, OptionType.PUT,
        body.strike, broken_width, "below"
    )
    
    if near_wing is None or broken_wing is None:
        return None
    
    # Calculate payoff
    payoff = calculate_bwb_payoff(near_wing, body, broken_wing, BWBType.PUT_BWB)
    
    # Validate
    is_valid, rejection_reason = validate_bwb_candidate(
        payoff, payoff["net_cost"], config, iv_regime
    )
    
    if not is_valid:
        return None
    
    # Estimate POP
    pop = estimate_bwb_pop(body, near_wing, broken_wing, spot, dte, BWBType.PUT_BWB)
    
    # Build legs
    legs = (
        OptionLeg(option=near_wing, side=LegSide.LONG, quantity=1),
        OptionLeg(option=body, side=LegSide.SHORT, quantity=2),
        OptionLeg(option=broken_wing, side=LegSide.LONG, quantity=1),
    )
    
    # Aggregate greeks
    near_greeks = estimate_greeks(near_wing, spot, dte)
    body_greeks = estimate_greeks(body, spot, dte)
    broken_greeks = estimate_greeks(broken_wing, spot, dte)
    
    aggregate_greeks = (
        near_greeks * 1 +
        body_greeks * -2 +
        broken_greeks * 1
    )
    
    # Build diagnostics
    actual_near_width = near_wing.strike - body.strike
    actual_broken_width = body.strike - broken_wing.strike
    
    diagnostics = StrategyDiagnostics(
        construction_method="delta_based_put_bwb",
        short_put_selection=f"Body at delta {body_delta:.2f}, strike ${body.strike}",
        short_call_selection="N/A (Put BWB)",
        wing_width_rationale=(
            f"Near wing ${actual_near_width:.0f} above body, "
            f"broken wing ${actual_broken_width:.0f} below "
            f"(ratio {actual_broken_width/actual_near_width:.1f}x)"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    # Max profit/loss from payoff perspective
    # For BWB: max_profit when underlying at body at expiration
    max_profit = payoff["max_profit"]
    max_loss = payoff["max_loss"]
    
    return StrategyCandidate(
        strategy_type="broken_wing_butterfly",
        underlying=chain.underlying.symbol,
        expiration=expiration,
        legs=legs,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=payoff["breakeven_lower"],
        breakeven_high=payoff["breakeven_upper"],
        probability_of_profit=pop,
        greeks=aggregate_greeks,
        diagnostics=diagnostics,
    )


def build_call_bwb(
    chain: OptionChainSnapshot,
    expiration: date,
    iv_regime: str,
    config: BWBConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """
    Build a Call Broken-Wing Butterfly candidate.
    
    Structure:
    - Long 1 Call at near_wing (lower strike)
    - Short 2 Calls at body (middle strike)
    - Long 1 Call at broken_wing (higher strike, wider)
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    # Adjust body delta for regime
    body_delta = config.strikes.body_delta
    if iv_regime == "high_iv":
        body_delta += config.strikes.high_iv_body_delta_adjustment
    
    # Find body strike
    body = find_body_strike(
        chain, expiration, OptionType.CALL, body_delta, config
    )
    if body is None:
        return None
    
    # Calculate wing widths
    near_width = config.strikes.near_wing_width
    broken_multiplier = config.strikes.broken_wing_multiplier
    if iv_regime == "stressed_iv":
        broken_multiplier = config.strikes.stressed_iv_broken_wing_multiplier
    broken_width = near_width * broken_multiplier
    
    # Find wing strikes
    # Near wing is BELOW body (lower strike call)
    near_wing = find_wing_strike(
        chain, expiration, OptionType.CALL,
        body.strike, near_width, "below"
    )
    
    # Broken wing is ABOVE body (higher strike call, wider)
    broken_wing = find_wing_strike(
        chain, expiration, OptionType.CALL,
        body.strike, broken_width, "above"
    )
    
    if near_wing is None or broken_wing is None:
        return None
    
    # Calculate payoff
    payoff = calculate_bwb_payoff(near_wing, body, broken_wing, BWBType.CALL_BWB)
    
    # Validate
    is_valid, rejection_reason = validate_bwb_candidate(
        payoff, payoff["net_cost"], config, iv_regime
    )
    
    if not is_valid:
        return None
    
    # Estimate POP
    pop = estimate_bwb_pop(body, near_wing, broken_wing, spot, dte, BWBType.CALL_BWB)
    
    # Build legs
    legs = (
        OptionLeg(option=near_wing, side=LegSide.LONG, quantity=1),
        OptionLeg(option=body, side=LegSide.SHORT, quantity=2),
        OptionLeg(option=broken_wing, side=LegSide.LONG, quantity=1),
    )
    
    # Aggregate greeks
    near_greeks = estimate_greeks(near_wing, spot, dte)
    body_greeks = estimate_greeks(body, spot, dte)
    broken_greeks = estimate_greeks(broken_wing, spot, dte)
    
    aggregate_greeks = (
        near_greeks * 1 +
        body_greeks * -2 +
        broken_greeks * 1
    )
    
    # Build diagnostics
    actual_near_width = body.strike - near_wing.strike
    actual_broken_width = broken_wing.strike - body.strike
    
    diagnostics = StrategyDiagnostics(
        construction_method="delta_based_call_bwb",
        short_put_selection="N/A (Call BWB)",
        short_call_selection=f"Body at delta {body_delta:.2f}, strike ${body.strike}",
        wing_width_rationale=(
            f"Near wing ${actual_near_width:.0f} below body, "
            f"broken wing ${actual_broken_width:.0f} above "
            f"(ratio {actual_broken_width/actual_near_width:.1f}x)"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    max_profit = payoff["max_profit"]
    max_loss = payoff["max_loss"]
    
    return StrategyCandidate(
        strategy_type="broken_wing_butterfly",
        underlying=chain.underlying.symbol,
        expiration=expiration,
        legs=legs,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=payoff["breakeven_lower"],
        breakeven_high=payoff["breakeven_upper"],
        probability_of_profit=pop,
        greeks=aggregate_greeks,
        diagnostics=diagnostics,
    )
