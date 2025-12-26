"""
Directional Debit Spread Builder

Pure construction logic for building debit spread candidates.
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
from .config import DirectionalDebitConfig, SpreadDirection, DEFAULT_DD_CONFIG


def estimate_greeks(quote: OptionQuote, spot: float, dte: int) -> GreeksSnapshot:
    """Get or estimate greeks for an option."""
    if quote.greeks is not None:
        return quote.greeks
    
    moneyness = (spot - quote.strike) / spot
    
    if quote.option_type == OptionType.PUT:
        delta = -0.5 + moneyness * 2.5
        delta = max(-0.95, min(-0.05, delta))
    else:
        delta = 0.5 + moneyness * 2.5
        delta = max(0.05, min(0.95, delta))
    
    gamma = 0.02 * max(0.1, 1 - abs(moneyness) * 5)
    theta = -0.03 * quote.mid if quote.mid > 0 else -0.01
    vega = 0.08 * max(0.2, 1 - abs(moneyness) * 3)
    
    return GreeksSnapshot(delta=delta, gamma=gamma, theta=theta, vega=vega, rho=0.0)


def find_long_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    target_delta: float,
    config: DirectionalDebitConfig,
) -> Optional[OptionQuote]:
    """
    Find the long (bought) strike for a debit spread.
    
    Long leg is near ATM or slightly ITM.
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    if option_type == OptionType.CALL:
        options = chain.get_calls(expiration)
        target = abs(target_delta)  # Positive for calls
    else:
        options = chain.get_puts(expiration)
        target = -abs(target_delta)  # Negative for puts
    
    if not options:
        return None
    
    best = None
    best_diff = float('inf')
    
    for opt in options:
        greeks = estimate_greeks(opt, spot, dte)
        diff = abs(greeks.delta - target)
        if diff < best_diff:
            best_diff = diff
            best = opt
    
    if best_diff > config.strikes.long_leg_delta_tolerance:
        return None
    
    return best


def find_short_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    option_type: OptionType,
    long_strike: float,
    spread_width: float,
    direction: SpreadDirection,
    config: DirectionalDebitConfig,
) -> Optional[OptionQuote]:
    """
    Find the short (sold) strike for a debit spread.
    
    For bull call: short strike is ABOVE long strike
    For bear put: short strike is BELOW long strike
    """
    if option_type == OptionType.CALL:
        options = chain.get_calls(expiration)
    else:
        options = chain.get_puts(expiration)
    
    if not options:
        return None
    
    if direction == SpreadDirection.BULLISH:
        # Bull call spread: short strike above long
        target_strike = long_strike + spread_width
        valid = [o for o in options if o.strike >= target_strike]
        if not valid:
            valid = [o for o in options if o.strike > long_strike]
        if not valid:
            return None
        return min(valid, key=lambda o: o.strike)
    else:
        # Bear put spread: short strike below long
        target_strike = long_strike - spread_width
        valid = [o for o in options if o.strike <= target_strike]
        if not valid:
            valid = [o for o in options if o.strike < long_strike]
        if not valid:
            return None
        return max(valid, key=lambda o: o.strike)


def calculate_debit_spread_payoff(
    long_option: OptionQuote,
    short_option: OptionQuote,
    direction: SpreadDirection,
) -> dict:
    """
    Calculate debit spread payoff characteristics.
    
    Returns dict with net_debit, max_profit, max_loss, breakeven, spread_width.
    """
    # Net debit = cost of long - credit from short
    net_debit = long_option.mid - short_option.mid
    
    # Spread width
    spread_width = abs(long_option.strike - short_option.strike)
    
    # Max loss = net debit paid
    max_loss = max(0, net_debit)
    
    # Max profit = spread width - net debit
    max_profit = max(0, spread_width - net_debit)
    
    # Breakeven calculation
    if direction == SpreadDirection.BULLISH:
        # Bull call: breakeven = long_strike + debit
        breakeven = long_option.strike + net_debit
    else:
        # Bear put: breakeven = long_strike - debit
        breakeven = long_option.strike - net_debit
    
    # Reward/risk ratio
    reward_risk = max_profit / max_loss if max_loss > 0 else 0
    
    # Debit as percentage of width
    debit_pct = net_debit / spread_width if spread_width > 0 else 1.0
    
    return {
        "net_debit": net_debit,
        "max_profit": max_profit,
        "max_loss": max_loss,
        "breakeven": breakeven,
        "spread_width": spread_width,
        "reward_risk": reward_risk,
        "debit_pct": debit_pct,
    }


def validate_debit_spread(
    payoff: dict,
    config: DirectionalDebitConfig,
    iv_regime: str,
) -> tuple[bool, Optional[str]]:
    """
    Validate a debit spread candidate.
    
    Returns (is_valid, rejection_reason).
    """
    # Determine max debit percentage based on regime
    if iv_regime == "stressed_iv":
        max_debit_pct = config.debit.stressed_iv_max_debit_pct
    elif iv_regime == "high_iv":
        max_debit_pct = config.debit.high_iv_max_debit_pct
    else:
        max_debit_pct = config.debit.max_debit_pct_of_width
    
    # Check debit percentage
    if payoff["debit_pct"] > max_debit_pct:
        return (
            False,
            f"Debit {payoff['debit_pct']:.1%} exceeds maximum {max_debit_pct:.1%}"
        )
    
    # Check reward/risk ratio
    if payoff["reward_risk"] < config.debit.min_reward_risk_ratio:
        return (
            False,
            f"Reward/risk {payoff['reward_risk']:.2f} below minimum "
            f"{config.debit.min_reward_risk_ratio}"
        )
    
    # Check spread width
    if payoff["spread_width"] < config.strikes.min_spread_width:
        return (
            False,
            f"Spread width ${payoff['spread_width']:.2f} below minimum "
            f"${config.strikes.min_spread_width:.2f}"
        )
    
    if payoff["spread_width"] > config.strikes.max_spread_width:
        return (
            False,
            f"Spread width ${payoff['spread_width']:.2f} exceeds maximum "
            f"${config.strikes.max_spread_width:.2f}"
        )
    
    # Check for positive debit (must pay for spread)
    if payoff["net_debit"] <= 0:
        return (False, "Invalid: not a debit spread (credit or zero cost)")
    
    return (True, None)


def estimate_pop_debit_spread(
    long_option: OptionQuote,
    short_option: OptionQuote,
    spot: float,
    dte: int,
    direction: SpreadDirection,
) -> float:
    """
    Estimate probability of profit for debit spread.
    
    Based on delta of the long option (probability of being ITM).
    """
    long_greeks = estimate_greeks(long_option, spot, dte)
    
    # POP approximation: probability that spread is profitable
    # For debit spread, need underlying to move through breakeven
    # Use long delta as proxy (adjusted down for the debit paid)
    
    if direction == SpreadDirection.BULLISH:
        # Bull call: need price to rise
        raw_pop = abs(long_greeks.delta)
    else:
        # Bear put: need price to fall
        raw_pop = abs(long_greeks.delta)
    
    # Adjust down since we need to cover the debit
    adjusted_pop = raw_pop * 0.85  # Rough adjustment
    
    return max(0.20, min(0.65, adjusted_pop))


def build_bull_call_spread(
    chain: OptionChainSnapshot,
    expiration: date,
    iv_regime: str,
    config: DirectionalDebitConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """
    Build a Bull Call Spread candidate.
    
    Structure:
    - Buy 1 Call at lower strike (near ATM)
    - Sell 1 Call at higher strike (OTM)
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    # Find long (bought) call near ATM
    long_call = find_long_strike(
        chain, expiration, OptionType.CALL,
        config.strikes.long_leg_delta, config
    )
    if long_call is None:
        return None
    
    # Determine spread width (adjusted for regime)
    spread_width = config.strikes.preferred_spread_width
    if iv_regime == "low_iv":
        spread_width *= config.strikes.low_iv_width_multiplier
    elif iv_regime in ("high_iv", "stressed_iv"):
        spread_width *= config.strikes.high_iv_width_multiplier
    
    # Round to nearest $5
    spread_width = round(spread_width / 5) * 5
    spread_width = max(config.strikes.min_spread_width, spread_width)
    
    # Find short (sold) call
    short_call = find_short_strike(
        chain, expiration, OptionType.CALL,
        long_call.strike, spread_width, SpreadDirection.BULLISH, config
    )
    if short_call is None:
        return None
    
    # Verify strike ordering
    if short_call.strike <= long_call.strike:
        return None
    
    # Calculate payoff
    payoff = calculate_debit_spread_payoff(long_call, short_call, SpreadDirection.BULLISH)
    
    # Validate
    is_valid, reason = validate_debit_spread(payoff, config, iv_regime)
    if not is_valid:
        return None
    
    # Build legs
    legs = (
        OptionLeg(option=long_call, side=LegSide.LONG, quantity=1),
        OptionLeg(option=short_call, side=LegSide.SHORT, quantity=1),
    )
    
    # Aggregate greeks
    long_greeks = estimate_greeks(long_call, spot, dte)
    short_greeks = estimate_greeks(short_call, spot, dte)
    net_greeks = long_greeks + (short_greeks * -1)
    
    # Estimate POP
    pop = estimate_pop_debit_spread(long_call, short_call, spot, dte, SpreadDirection.BULLISH)
    
    diagnostics = StrategyDiagnostics(
        construction_method="bull_call_spread",
        short_put_selection="N/A (Call spread)",
        short_call_selection=f"Short call at ${short_call.strike} (OTM)",
        wing_width_rationale=(
            f"Bull call: Long ${long_call.strike} / Short ${short_call.strike}, "
            f"width ${payoff['spread_width']:.0f}, debit ${payoff['net_debit']:.2f}"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type="directional_debit_spread",
        underlying=chain.underlying.symbol,
        expiration=expiration,
        legs=legs,
        max_profit=payoff["max_profit"],
        max_loss=payoff["max_loss"],
        breakeven_low=payoff["breakeven"],
        breakeven_high=payoff["breakeven"],  # Single breakeven for debit spread
        probability_of_profit=pop,
        greeks=net_greeks,
        diagnostics=diagnostics,
    )


def build_bear_put_spread(
    chain: OptionChainSnapshot,
    expiration: date,
    iv_regime: str,
    config: DirectionalDebitConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """
    Build a Bear Put Spread candidate.
    
    Structure:
    - Buy 1 Put at higher strike (near ATM)
    - Sell 1 Put at lower strike (OTM)
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    # Find long (bought) put near ATM
    long_put = find_long_strike(
        chain, expiration, OptionType.PUT,
        config.strikes.long_leg_delta, config
    )
    if long_put is None:
        return None
    
    # Determine spread width
    spread_width = config.strikes.preferred_spread_width
    if iv_regime == "low_iv":
        spread_width *= config.strikes.low_iv_width_multiplier
    elif iv_regime in ("high_iv", "stressed_iv"):
        spread_width *= config.strikes.high_iv_width_multiplier
    
    spread_width = round(spread_width / 5) * 5
    spread_width = max(config.strikes.min_spread_width, spread_width)
    
    # Find short (sold) put
    short_put = find_short_strike(
        chain, expiration, OptionType.PUT,
        long_put.strike, spread_width, SpreadDirection.BEARISH, config
    )
    if short_put is None:
        return None
    
    # Verify strike ordering
    if short_put.strike >= long_put.strike:
        return None
    
    # Calculate payoff
    payoff = calculate_debit_spread_payoff(long_put, short_put, SpreadDirection.BEARISH)
    
    # Validate
    is_valid, reason = validate_debit_spread(payoff, config, iv_regime)
    if not is_valid:
        return None
    
    # Build legs
    legs = (
        OptionLeg(option=long_put, side=LegSide.LONG, quantity=1),
        OptionLeg(option=short_put, side=LegSide.SHORT, quantity=1),
    )
    
    # Aggregate greeks
    long_greeks = estimate_greeks(long_put, spot, dte)
    short_greeks = estimate_greeks(short_put, spot, dte)
    net_greeks = long_greeks + (short_greeks * -1)
    
    # Estimate POP
    pop = estimate_pop_debit_spread(long_put, short_put, spot, dte, SpreadDirection.BEARISH)
    
    diagnostics = StrategyDiagnostics(
        construction_method="bear_put_spread",
        short_put_selection=f"Short put at ${short_put.strike} (OTM)",
        short_call_selection="N/A (Put spread)",
        wing_width_rationale=(
            f"Bear put: Long ${long_put.strike} / Short ${short_put.strike}, "
            f"width ${payoff['spread_width']:.0f}, debit ${payoff['net_debit']:.2f}"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    return StrategyCandidate(
        strategy_type="directional_debit_spread",
        underlying=chain.underlying.symbol,
        expiration=expiration,
        legs=legs,
        max_profit=payoff["max_profit"],
        max_loss=payoff["max_loss"],
        breakeven_low=payoff["breakeven"],
        breakeven_high=payoff["breakeven"],
        probability_of_profit=pop,
        greeks=net_greeks,
        diagnostics=diagnostics,
    )
