"""
Iron Condor Builder

Pure construction logic for building Iron Condor candidates.
No side effects — deterministic transformation of inputs to candidates.
"""

from datetime import date
from typing import Optional

from .models import (
    OptionType,
    LegSide,
    OptionLeg,
    OptionQuote,
    GreeksSnapshot,
    StrategyCandidate,
    StrategyDiagnostics,
    OptionChainSnapshot,
)
from .config import IronCondorConfig, DEFAULT_IC_CONFIG


def estimate_delta(
    spot: float,
    strike: float,
    option_type: OptionType,
    dte: int,
    config: IronCondorConfig,
) -> float:
    """
    Estimate delta when not provided by data source.
    
    Uses a simplified model based on moneyness.
    This is approximate — real greeks should be preferred.
    """
    if dte <= 0:
        # At expiration
        if option_type == OptionType.CALL:
            return 1.0 if spot > strike else 0.0
        else:
            return -1.0 if spot < strike else 0.0
    
    # Calculate moneyness
    moneyness_pct = (spot - strike) / spot
    
    if option_type == OptionType.CALL:
        # Calls: positive moneyness = ITM
        if abs(moneyness_pct) < 0.01:
            return config.greeks.atm_call_delta
        
        # Approximate delta decay
        base_delta = config.greeks.atm_call_delta
        adjustment = moneyness_pct / config.greeks.delta_decay_per_pct_otm
        delta = base_delta + adjustment * 0.5
        return max(0.01, min(0.99, delta))
    else:
        # Puts: negative moneyness = ITM
        if abs(moneyness_pct) < 0.01:
            return config.greeks.atm_put_delta
        
        base_delta = config.greeks.atm_put_delta
        adjustment = -moneyness_pct / config.greeks.delta_decay_per_pct_otm
        delta = base_delta + adjustment * 0.5
        return max(-0.99, min(-0.01, delta))


def estimate_greeks(
    quote: OptionQuote,
    spot: float,
    dte: int,
    config: IronCondorConfig,
) -> GreeksSnapshot:
    """
    Estimate greeks for an option when not provided.
    
    Uses simplified models — real greeks should be preferred when available.
    """
    # Use provided greeks if available
    if quote.greeks is not None:
        return quote.greeks
    
    delta = estimate_delta(spot, quote.strike, quote.option_type, dte, config)
    
    # Simplified gamma (peaks ATM, decays OTM)
    moneyness = abs(spot - quote.strike) / spot
    gamma_base = 0.05 / max(1, dte / 30)
    gamma = gamma_base * max(0.1, 1 - moneyness * 5)
    
    # Theta (time decay, negative for long options)
    theta = -quote.mid * config.greeks.theta_pct_per_day
    
    # Vega (IV sensitivity, peaks ATM)
    vega = config.greeks.vega_atm_estimate * max(0.2, 1 - moneyness * 3)
    
    return GreeksSnapshot(
        delta=delta,
        gamma=gamma,
        theta=theta,
        vega=vega,
        rho=0.0,
    )


def find_short_put_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    target_delta: float,
    config: IronCondorConfig,
) -> Optional[OptionQuote]:
    """
    Find the optimal short put strike based on target delta.
    
    Returns the put option closest to target delta.
    """
    puts = chain.get_puts(expiration)
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    if not puts:
        return None
    
    # Filter to OTM puts only (strike < spot)
    otm_puts = [p for p in puts if p.strike < spot]
    if not otm_puts:
        return None
    
    # Find closest to target delta
    best_put = None
    best_delta_diff = float('inf')
    
    for put in otm_puts:
        if put.greeks:
            delta = put.greeks.delta
        else:
            delta = estimate_delta(spot, put.strike, OptionType.PUT, dte, config)
        
        delta_diff = abs(delta - target_delta)
        if delta_diff < best_delta_diff:
            best_delta_diff = delta_diff
            best_put = put
    
    # Check if within tolerance
    if best_delta_diff > config.strikes.delta_tolerance:
        return None
    
    return best_put


def find_short_call_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    target_delta: float,
    config: IronCondorConfig,
) -> Optional[OptionQuote]:
    """
    Find the optimal short call strike based on target delta.
    
    Returns the call option closest to target delta.
    """
    calls = chain.get_calls(expiration)
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    if not calls:
        return None
    
    # Filter to OTM calls only (strike > spot)
    otm_calls = [c for c in calls if c.strike > spot]
    if not otm_calls:
        return None
    
    # Find closest to target delta
    best_call = None
    best_delta_diff = float('inf')
    
    for call in otm_calls:
        if call.greeks:
            delta = call.greeks.delta
        else:
            delta = estimate_delta(spot, call.strike, OptionType.CALL, dte, config)
        
        delta_diff = abs(delta - target_delta)
        if delta_diff < best_delta_diff:
            best_delta_diff = delta_diff
            best_call = call
    
    # Check if within tolerance
    if best_delta_diff > config.strikes.delta_tolerance:
        return None
    
    return best_call


def find_long_put_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    short_put_strike: float,
    wing_width: float,
) -> Optional[OptionQuote]:
    """
    Find the long put strike for the protective wing.
    
    Long put is placed below the short put by wing_width.
    """
    target_strike = short_put_strike - wing_width
    puts = chain.get_puts(expiration)
    
    if not puts:
        return None
    
    # Find the closest strike at or below target
    valid_puts = [p for p in puts if p.strike <= target_strike]
    if not valid_puts:
        # If no exact match, find closest available
        valid_puts = [p for p in puts if p.strike < short_put_strike]
        if not valid_puts:
            return None
    
    # Get the one closest to target
    return max(valid_puts, key=lambda p: p.strike)


def find_long_call_strike(
    chain: OptionChainSnapshot,
    expiration: date,
    short_call_strike: float,
    wing_width: float,
) -> Optional[OptionQuote]:
    """
    Find the long call strike for the protective wing.
    
    Long call is placed above the short call by wing_width.
    """
    target_strike = short_call_strike + wing_width
    calls = chain.get_calls(expiration)
    
    if not calls:
        return None
    
    # Find the closest strike at or above target
    valid_calls = [c for c in calls if c.strike >= target_strike]
    if not valid_calls:
        # If no exact match, find closest available
        valid_calls = [c for c in calls if c.strike > short_call_strike]
        if not valid_calls:
            return None
    
    # Get the one closest to target
    return min(valid_calls, key=lambda c: c.strike)


def calculate_wing_width(
    credit: float,
    iv_regime: str,
    config: IronCondorConfig,
) -> float:
    """
    Calculate optimal wing width based on credit and regime.
    
    Args:
        credit: Net credit received
        iv_regime: Volatility regime ('low_iv', 'normal_iv', 'high_iv', 'stressed_iv')
        config: IC configuration
    
    Returns:
        Recommended wing width
    """
    # Start with minimum based on credit
    min_from_credit = credit * config.wings.min_wing_width_ratio
    base_width = max(config.wings.min_wing_width, min_from_credit)
    
    # Apply regime adjustments
    if iv_regime == "stressed_iv":
        base_width *= config.wings.stressed_iv_wing_multiplier
    elif iv_regime == "high_iv":
        base_width *= config.wings.high_iv_wing_multiplier
    
    # Ensure we don't go below minimum
    return max(config.wings.min_wing_width, base_width)


def validate_candidate(
    candidate: StrategyCandidate,
    config: IronCondorConfig,
) -> tuple[bool, Optional[str]]:
    """
    Validate a candidate against configuration rules.
    
    Returns:
        Tuple of (is_valid, rejection_reason)
    """
    # Check return on risk
    if candidate.return_on_risk < config.validation.min_return_on_risk:
        return (
            False,
            f"Return on risk {candidate.return_on_risk:.2%} below minimum "
            f"{config.validation.min_return_on_risk:.2%}"
        )
    
    # Check minimum credit
    if candidate.max_profit < config.validation.min_credit:
        return (
            False,
            f"Credit ${candidate.max_profit:.2f} below minimum "
            f"${config.validation.min_credit:.2f}"
        )
    
    # Check POP
    if candidate.probability_of_profit < config.validation.min_probability_of_profit:
        return (
            False,
            f"POP {candidate.probability_of_profit:.1%} below minimum "
            f"{config.validation.min_probability_of_profit:.1%}"
        )
    
    # Check wing symmetry
    put_width = candidate.put_wing_width
    call_width = candidate.call_wing_width
    
    if put_width > 0 and call_width > 0:
        asymmetry = max(put_width, call_width) / min(put_width, call_width)
        if asymmetry > config.wings.max_wing_asymmetry_ratio:
            return (
                False,
                f"Wing asymmetry {asymmetry:.2f}x exceeds maximum "
                f"{config.wings.max_wing_asymmetry_ratio}x"
            )
    
    # Check minimum wing width
    if put_width < config.wings.min_wing_width:
        return (
            False,
            f"Put wing width ${put_width:.2f} below minimum "
            f"${config.wings.min_wing_width:.2f}"
        )
    
    if call_width < config.wings.min_wing_width:
        return (
            False,
            f"Call wing width ${call_width:.2f} below minimum "
            f"${config.wings.min_wing_width:.2f}"
        )
    
    return (True, None)


def build_iron_condor(
    chain: OptionChainSnapshot,
    expiration: date,
    iv_regime: str,
    config: IronCondorConfig,
    regime_adjustments: list[str],
) -> Optional[StrategyCandidate]:
    """
    Build a single Iron Condor candidate for a given expiration.
    
    Args:
        chain: Option chain snapshot
        expiration: Target expiration date
        iv_regime: Current volatility regime
        config: IC configuration
        regime_adjustments: List of regime adjustments applied (for diagnostics)
    
    Returns:
        StrategyCandidate if successful, None if construction fails
    """
    spot = chain.underlying.price
    dte = (expiration - date.today()).days
    
    # Apply regime adjustments to target deltas
    put_delta = config.strikes.short_put_delta
    call_delta = config.strikes.short_call_delta
    
    if iv_regime == "high_iv":
        put_delta += config.strikes.high_iv_delta_adjustment
        call_delta -= config.strikes.high_iv_delta_adjustment
    elif iv_regime == "stressed_iv":
        put_delta += config.strikes.stressed_iv_delta_adjustment
        call_delta -= config.strikes.stressed_iv_delta_adjustment
    
    # Find short strikes
    short_put = find_short_put_strike(chain, expiration, put_delta, config)
    short_call = find_short_call_strike(chain, expiration, call_delta, config)
    
    if short_put is None or short_call is None:
        return None
    
    # Calculate preliminary credit to determine wing width
    preliminary_credit = short_put.mid + short_call.mid
    wing_width = calculate_wing_width(preliminary_credit, iv_regime, config)
    
    # Round wing width to nearest common increment (e.g., $5)
    wing_width = round(wing_width / 5) * 5
    wing_width = max(config.wings.min_wing_width, wing_width)
    
    # Find long strikes
    long_put = find_long_put_strike(chain, expiration, short_put.strike, wing_width)
    long_call = find_long_call_strike(chain, expiration, short_call.strike, wing_width)
    
    if long_put is None or long_call is None:
        return None
    
    # Build option legs
    legs = (
        OptionLeg(option=long_put, side=LegSide.LONG, quantity=1),
        OptionLeg(option=short_put, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=short_call, side=LegSide.SHORT, quantity=1),
        OptionLeg(option=long_call, side=LegSide.LONG, quantity=1),
    )
    
    # Calculate net credit
    net_credit = (
        short_put.mid + short_call.mid  # Credit from shorts
        - long_put.mid - long_call.mid   # Debit for longs
    )
    
    if net_credit <= 0:
        return None  # Not a valid credit spread
    
    # Calculate actual wing widths
    put_wing_width = short_put.strike - long_put.strike
    call_wing_width = long_call.strike - short_call.strike
    max_wing_width = max(put_wing_width, call_wing_width)
    
    # Calculate risk/reward
    max_profit = net_credit
    max_loss = max_wing_width - net_credit
    
    # Calculate breakevens
    breakeven_low = short_put.strike - net_credit
    breakeven_high = short_call.strike + net_credit
    
    # Estimate probability of profit
    # Simplified: 1 - |put_delta| - |call_delta|
    short_put_greeks = estimate_greeks(short_put, spot, dte, config)
    short_call_greeks = estimate_greeks(short_call, spot, dte, config)
    
    pop = 1.0 - abs(short_put_greeks.delta) - abs(short_call_greeks.delta)
    pop = max(0.0, min(1.0, pop))
    
    # Aggregate greeks
    long_put_greeks = estimate_greeks(long_put, spot, dte, config)
    long_call_greeks = estimate_greeks(long_call, spot, dte, config)
    
    aggregate_greeks = (
        long_put_greeks * 1      # Long put
        + short_put_greeks * -1   # Short put
        + short_call_greeks * -1  # Short call
        + long_call_greeks * 1    # Long call
    )
    
    # Build diagnostics
    diagnostics = StrategyDiagnostics(
        construction_method="delta_based",
        short_put_selection=f"Target delta {put_delta:.2f}, actual {short_put_greeks.delta:.2f}",
        short_call_selection=f"Target delta {call_delta:.2f}, actual {short_call_greeks.delta:.2f}",
        wing_width_rationale=(
            f"Width ${max_wing_width:.0f} based on credit ${net_credit:.2f} "
            f"(ratio {max_wing_width/net_credit:.1f}x)"
        ),
        regime_adjustments=tuple(regime_adjustments),
        warnings=(),
        rejection_reason=None,
    )
    
    # Build candidate
    candidate = StrategyCandidate(
        strategy_type="iron_condor",
        underlying=chain.underlying.symbol,
        expiration=expiration,
        legs=legs,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven_low=breakeven_low,
        breakeven_high=breakeven_high,
        probability_of_profit=pop,
        greeks=aggregate_greeks,
        diagnostics=diagnostics,
    )
    
    # Validate
    is_valid, rejection_reason = validate_candidate(candidate, config)
    
    if not is_valid:
        # Return candidate with rejection reason for transparency
        diagnostics = StrategyDiagnostics(
            construction_method=diagnostics.construction_method,
            short_put_selection=diagnostics.short_put_selection,
            short_call_selection=diagnostics.short_call_selection,
            wing_width_rationale=diagnostics.wing_width_rationale,
            regime_adjustments=diagnostics.regime_adjustments,
            warnings=diagnostics.warnings,
            rejection_reason=rejection_reason,
        )
        return None
    
    return candidate
