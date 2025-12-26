"""
Calendar / Diagonal Builder

Pure construction logic for building calendar and diagonal spread candidates.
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
from .config import CalendarDiagonalConfig, SpreadType, DEFAULT_CD_CONFIG


def estimate_greeks(quote: OptionQuote, spot: float, dte: int) -> GreeksSnapshot:
    """Get or estimate greeks for an option."""
    if quote.greeks is not None:
        return quote.greeks
    
    moneyness = (spot - quote.strike) / spot
    
    if quote.option_type == OptionType.PUT:
        delta = -0.5 + moneyness * 3
        delta = max(-0.95, min(-0.05, delta))
    else:
        delta = 0.5 + moneyness * 3
        delta = max(0.05, min(0.95, delta))
    
    # Vega increases with DTE, peaks ATM
    time_factor = (dte / 30) ** 0.5
    atm_factor = 1 - abs(moneyness) * 5
    vega = 0.15 * time_factor * max(0.2, atm_factor)
    
    # Theta decreases with DTE (more negative for near-term)
    theta = -0.03 * (30 / max(dte, 1)) ** 0.5 * max(0.2, atm_factor)
    
    gamma = 0.02 * max(0.1, atm_factor) / time_factor
    
    return GreeksSnapshot(delta=delta, gamma=gamma, theta=theta, vega=vega, rho=0.0)


def find_atm_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    config: CalendarDiagonalConfig,
) -> Optional[OptionQuote]:
    """Find the ATM or near-ATM strike for a given expiration."""
    spot = chain.underlying.price
    
    if option_type == OptionType.CALL:
        options = chain.get_calls(expiration)
    else:
        options = chain.get_puts(expiration)
    
    if not options:
        return None
    
    tolerance = spot * config.strikes.atm_tolerance_pct
    
    # Find closest to ATM
    best = min(options, key=lambda o: abs(o.strike - spot))
    
    if abs(best.strike - spot) > tolerance * 2:
        return None
    
    return best


def find_strike_by_delta(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    target_delta: float,
    spot: float,
) -> Optional[OptionQuote]:
    """Find option closest to target delta."""
    if option_type == OptionType.CALL:
        options = chain.get_calls(expiration)
    else:
        options = chain.get_puts(expiration)
    
    if not options:
        return None
    
    dte = (expiration - date.today()).days
    
    best = None
    best_diff = float('inf')
    
    for opt in options:
        greeks = estimate_greeks(opt, spot, dte)
        diff = abs(greeks.delta - target_delta)
        if diff < best_diff:
            best_diff = diff
            best = opt
    
    return best


def find_shifted_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    base_strike: float,
    shift: float,
    direction: str,
) -> Optional[OptionQuote]:
    """Find a strike shifted from base by specified amount."""
    if option_type == OptionType.CALL:
        options = chain.get_calls(expiration)
    else:
        options = chain.get_puts(expiration)
    
    if not options:
        return None
    
    if direction == "higher":
        target = base_strike + shift
        valid = [o for o in options if o.strike >= target]
        if not valid:
            return None
        return min(valid, key=lambda o: o.strike)
    else:
        target = base_strike - shift
        valid = [o for o in options if o.strike <= target]
        if not valid:
            return None
        return max(valid, key=lambda o: o.strike)


def calculate_calendar_payoff(
    near_leg: OptionQuote,
    far_leg: OptionQuote,
    near_dte: int,
    far_dte: int,
) -> dict:
    """
    Calculate calendar spread payoff characteristics.
    
    Calendar: Sell near-term, Buy far-term at same strike.
    Max loss = net debit paid.
    Max profit is approximate (depends on IV at near expiration).
    """
    # Net debit = far_leg cost - near_leg credit
    net_debit = far_leg.mid - near_leg.mid
    
    max_loss = max(0, net_debit)
    
    # Approximate max profit: near leg decays, far leg retains value
    # At near expiration, if ATM, far leg worth approximately its theta decay
    # This is a rough approximation
    near_decay_factor = 0.7  # Near leg loses ~70% if ATM at expiration
    far_decay_factor = 0.85  # Far leg retains ~85%
    
    estimated_near_value_at_exp = near_leg.mid * (1 - near_decay_factor)
    estimated_far_value_at_exp = far_leg.mid * far_decay_factor
    
    max_profit_approx = estimated_far_value_at_exp - estimated_near_value_at_exp - net_debit
    max_profit_approx = max(0, max_profit_approx)
    
    return {
        "net_debit": net_debit,
        "max_loss": max_loss,
        "max_profit": max_profit_approx,
        "strike": near_leg.strike,
        "near_dte": near_dte,
        "far_dte": far_dte,
    }


def calculate_diagonal_payoff(
    near_leg: OptionQuote,
    far_leg: OptionQuote,
    near_dte: int,
    far_dte: int,
) -> dict:
    """
    Calculate diagonal spread payoff characteristics.
    
    Diagonal: Sell near-term at strike X, Buy far-term at strike Y.
    """
    net_debit = far_leg.mid - near_leg.mid
    max_loss = max(0, net_debit)
    
    # Diagonal has more complex payoff depending on strike relationship
    strike_diff = abs(far_leg.strike - near_leg.strike)
    
    # Approximate max profit
    near_decay_factor = 0.65
    far_decay_factor = 0.80
    
    max_profit_approx = (
        far_leg.mid * far_decay_factor 
        - near_leg.mid * (1 - near_decay_factor) 
        - net_debit
    )
    max_profit_approx = max(0, max_profit_approx)
    
    return {
        "net_debit": net_debit,
        "max_loss": max_loss,
        "max_profit": max_profit_approx,
        "near_strike": near_leg.strike,
        "far_strike": far_leg.strike,
        "strike_diff": strike_diff,
        "near_dte": near_dte,
        "far_dte": far_dte,
    }


def validate_calendar_diagonal(
    near_greeks: GreeksSnapshot,
    far_greeks: GreeksSnapshot,
    payoff: dict,
    spot: float,
    config: CalendarDiagonalConfig,
) -> tuple[bool, Optional[str]]:
    """Validate a calendar/diagonal candidate."""
    
    # Net greeks (short near, long far)
    net_vega = far_greeks.vega - near_greeks.vega
    net_theta = far_greeks.theta - near_greeks.theta  # Note: both negative, so net is difference
    
    # Must be long vega
    if net_vega < config.greeks.min_net_vega:
        return (False, f"Net vega {net_vega:.3f} below minimum {config.greeks.min_net_vega}")
    
    # Check debit limits
    max_debit = min(
        config.validation.max_debit_absolute,
        spot * config.validation.max_debit_pct
    )
    
    if payoff["net_debit"] > max_debit:
        return (False, f"Net debit ${payoff['net_debit']:.2f} exceeds max ${max_debit:.2f}")
    
    # Check profit potential
    if payoff["max_loss"] > 0:
        profit_ratio = payoff["max_profit"] / payoff["max_loss"]
        if profit_ratio < config.validation.min_profit_potential_pct:
            return (False, f"Profit ratio {profit_ratio:.2f} below minimum")
    
    return (True, None)


def estimate_pop_calendar(payoff: dict) -> float:
    """Estimate probability of profit for calendar spread."""
    # Calendars profit when underlying stays near strike
    # Approximate based on typical calendar characteristics
    if payoff["max_profit"] <= 0 or payoff["max_loss"] <= 0:
        return 0.3
    
    ratio = payoff["max_profit"] / payoff["max_loss"]
    pop = 0.35 + min(0.25, ratio * 0.1)
    return min(0.60, max(0.25, pop))


def build_calendar_spread(
    chain: OptionChainSnapshot,
    near_exp: date,
    far_exp: date,
    option_type: OptionType,
    iv_regime: str,
    config: CalendarDiagonalConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """Build a calendar spread candidate."""
    spot = chain.underlying.price
    near_dte = (near_exp - date.today()).days
    far_dte = (far_exp - date.today()).days
    
    # Find ATM strikes
    near_option = find_atm_strike(chain, near_exp, option_type, config)
    far_option = chain.get_quote(far_exp, near_option.strike if near_option else spot, option_type)
    
    if near_option is None:
        return None
    
    # Find matching strike in far expiration
    if option_type == OptionType.CALL:
        far_options = chain.get_calls(far_exp)
    else:
        far_options = chain.get_puts(far_exp)
    
    far_option = None
    for opt in far_options:
        if opt.strike == near_option.strike:
            far_option = opt
            break
    
    if far_option is None:
        # Find closest strike
        if far_options:
            far_option = min(far_options, key=lambda o: abs(o.strike - near_option.strike))
        else:
            return None
    
    # Calculate payoff
    payoff = calculate_calendar_payoff(near_option, far_option, near_dte, far_dte)
    
    # Get greeks
    near_greeks = estimate_greeks(near_option, spot, near_dte)
    far_greeks = estimate_greeks(far_option, spot, far_dte)
    
    # Validate
    is_valid, reason = validate_calendar_diagonal(near_greeks, far_greeks, payoff, spot, config)
    if not is_valid:
        return None
    
    # Build legs: Short near, Long far
    legs = (
        OptionLeg(option=near_option, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=far_option, side=LegSide.LONG, quantity=1),
    )
    
    # Aggregate greeks (short near + long far)
    net_greeks = far_greeks + (near_greeks * -1)
    
    # Estimate POP
    pop = estimate_pop_calendar(payoff)
    
    # Breakevens for calendar are approximate
    breakeven_low = near_option.strike - payoff["max_profit"]
    breakeven_high = near_option.strike + payoff["max_profit"]
    
    spread_type = SpreadType.CALENDAR_CALL if option_type == OptionType.CALL else SpreadType.CALENDAR_PUT
    
    diagnostics = StrategyDiagnostics(
        construction_method=f"{spread_type.value}_atm",
        short_put_selection=f"Near: {near_dte} DTE @ ${near_option.strike}" if option_type == OptionType.PUT else "N/A",
        short_call_selection=f"Near: {near_dte} DTE @ ${near_option.strike}" if option_type == OptionType.CALL else "N/A",
        wing_width_rationale=f"Calendar: Same strike ${near_option.strike}, DTE gap {far_dte - near_dte} days",
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type="calendar_diagonal",
        underlying=chain.underlying.symbol,
        expiration=far_exp,  # Use far expiration as primary
        legs=legs,
        max_profit=payoff["max_profit"],
        max_loss=payoff["max_loss"],
        breakeven_low=breakeven_low,
        breakeven_high=breakeven_high,
        probability_of_profit=pop,
        greeks=net_greeks,
        diagnostics=diagnostics,
    )


def build_diagonal_spread(
    chain: OptionChainSnapshot,
    near_exp: date,
    far_exp: date,
    option_type: OptionType,
    direction: str,  # "bullish" or "bearish"
    iv_regime: str,
    config: CalendarDiagonalConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """Build a diagonal spread candidate."""
    spot = chain.underlying.price
    near_dte = (near_exp - date.today()).days
    far_dte = (far_exp - date.today()).days
    
    # Find near-term ATM
    near_option = find_atm_strike(chain, near_exp, option_type, config)
    if near_option is None:
        return None
    
    # Determine far strike shift
    shift = config.strikes.diagonal_strike_shift
    
    if option_type == OptionType.CALL:
        if direction == "bullish":
            # Far strike lower (more ITM) for bullish call diagonal
            far_option = find_shifted_strike(chain, far_exp, option_type, near_option.strike, shift, "lower")
        else:
            # Far strike higher for bearish
            far_option = find_shifted_strike(chain, far_exp, option_type, near_option.strike, shift, "higher")
    else:  # PUT
        if direction == "bullish":
            # Far strike lower for bullish put diagonal
            far_option = find_shifted_strike(chain, far_exp, option_type, near_option.strike, shift, "lower")
        else:
            # Far strike higher for bearish
            far_option = find_shifted_strike(chain, far_exp, option_type, near_option.strike, shift, "higher")
    
    if far_option is None:
        return None
    
    # Calculate payoff
    payoff = calculate_diagonal_payoff(near_option, far_option, near_dte, far_dte)
    
    # Get greeks
    near_greeks = estimate_greeks(near_option, spot, near_dte)
    far_greeks = estimate_greeks(far_option, spot, far_dte)
    
    # Validate
    is_valid, reason = validate_calendar_diagonal(near_greeks, far_greeks, payoff, spot, config)
    if not is_valid:
        return None
    
    # Build legs
    legs = (
        OptionLeg(option=near_option, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=far_option, side=LegSide.LONG, quantity=1),
    )
    
    net_greeks = far_greeks + (near_greeks * -1)
    pop = estimate_pop_calendar(payoff)
    
    # Breakevens
    avg_strike = (near_option.strike + far_option.strike) / 2
    breakeven_low = avg_strike - payoff["max_profit"]
    breakeven_high = avg_strike + payoff["max_profit"]
    
    if option_type == OptionType.CALL:
        spread_type = SpreadType.DIAGONAL_CALL_BULLISH if direction == "bullish" else SpreadType.DIAGONAL_CALL_BEARISH
    else:
        spread_type = SpreadType.DIAGONAL_PUT_BULLISH if direction == "bullish" else SpreadType.DIAGONAL_PUT_BEARISH
    
    diagnostics = StrategyDiagnostics(
        construction_method=f"{spread_type.value}",
        short_put_selection=f"Near: {near_dte} DTE @ ${near_option.strike}" if option_type == OptionType.PUT else "N/A",
        short_call_selection=f"Near: {near_dte} DTE @ ${near_option.strike}" if option_type == OptionType.CALL else "N/A",
        wing_width_rationale=(
            f"Diagonal: Near ${near_option.strike} -> Far ${far_option.strike}, "
            f"shift ${abs(far_option.strike - near_option.strike):.0f}, {direction}"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type="calendar_diagonal",
        underlying=chain.underlying.symbol,
        expiration=far_exp,
        legs=legs,
        max_profit=payoff["max_profit"],
        max_loss=payoff["max_loss"],
        breakeven_low=breakeven_low,
        breakeven_high=breakeven_high,
        probability_of_profit=pop,
        greeks=net_greeks,
        diagnostics=diagnostics,
    )
