"""
Core Validation Logic

Validates individual data components (price, volatility, chain).
"""

from datetime import datetime, date
from typing import List, Optional, Dict, Any

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)

from .models import (
    ValidationIssue,
    IssueSeverity,
    PriceValidationResult,
    VolatilityValidationResult,
    ChainValidationResult,
)
from .config import ValidationConfig, DEFAULT_VALIDATION_CONFIG


def validate_price(
    price_snapshot: Optional[PriceSnapshot],
    provider: str,
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> PriceValidationResult:
    """
    Validate a single price snapshot.
    
    Checks:
    - Price is present
    - Price is within valid bounds
    - Data is not stale
    """
    issues: List[ValidationIssue] = []
    
    if price_snapshot is None:
        issues.append(ValidationIssue(
            code="PRICE_MISSING",
            severity=IssueSeverity.WARNING,
            message=f"No price data from {provider}",
            component="price",
            details={"provider": provider},
        ))
        return PriceValidationResult(
            is_valid=False,
            selected_price=None,
            selected_provider=None,
            issues=issues,
        )
    
    price = price_snapshot.spot_price
    
    # Check price bounds
    if price < config.price.min_price:
        issues.append(ValidationIssue(
            code="PRICE_TOO_LOW",
            severity=IssueSeverity.BLOCKING,
            message=f"Price {price} below minimum {config.price.min_price}",
            component="price",
            details={"price": price, "min": config.price.min_price},
        ))
        return PriceValidationResult(
            is_valid=False,
            selected_price=None,
            selected_provider=provider,
            issues=issues,
        )
    
    if price > config.price.max_price:
        issues.append(ValidationIssue(
            code="PRICE_TOO_HIGH",
            severity=IssueSeverity.BLOCKING,
            message=f"Price {price} above maximum {config.price.max_price}",
            component="price",
            details={"price": price, "max": config.price.max_price},
        ))
        return PriceValidationResult(
            is_valid=False,
            selected_price=None,
            selected_provider=provider,
            issues=issues,
        )
    
    # Check staleness
    if price_snapshot.timestamp:
        age = (datetime.now() - price_snapshot.timestamp).total_seconds()
        if age > config.price.stale_threshold_seconds:
            issues.append(ValidationIssue(
                code="PRICE_STALE",
                severity=IssueSeverity.WARNING,
                message=f"Price data is {age:.0f}s old (threshold: {config.price.stale_threshold_seconds}s)",
                component="price",
                details={"age_seconds": age},
            ))
    
    return PriceValidationResult(
        is_valid=True,
        selected_price=price,
        selected_provider=provider,
        price_by_provider={provider: price},
        issues=issues,
    )


def validate_volatility(
    vol_snapshot: Optional[VolatilitySnapshot],
    provider: str,
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> VolatilityValidationResult:
    """
    Validate a single volatility snapshot.
    
    Checks:
    - IV is present
    - IV is within valid bounds (0-300%)
    - IV rank is valid if present
    """
    issues: List[ValidationIssue] = []
    
    if vol_snapshot is None:
        issues.append(ValidationIssue(
            code="VOLATILITY_MISSING",
            severity=IssueSeverity.WARNING,
            message=f"No volatility data from {provider}",
            component="volatility",
            details={"provider": provider},
        ))
        return VolatilityValidationResult(
            is_valid=False,
            selected_iv=None,
            selected_provider=None,
            issues=issues,
        )
    
    iv = vol_snapshot.iv_current
    
    # Check IV bounds
    if iv < config.volatility.iv_min:
        issues.append(ValidationIssue(
            code="IV_TOO_LOW",
            severity=IssueSeverity.WARNING,
            message=f"IV {iv:.2%} below minimum {config.volatility.iv_min:.2%}",
            component="volatility",
            details={"iv": iv, "min": config.volatility.iv_min},
        ))
    
    if iv > config.volatility.iv_max:
        issues.append(ValidationIssue(
            code="IV_TOO_HIGH",
            severity=IssueSeverity.BLOCKING,
            message=f"IV {iv:.2%} above maximum {config.volatility.iv_max:.2%}",
            component="volatility",
            details={"iv": iv, "max": config.volatility.iv_max},
        ))
        return VolatilityValidationResult(
            is_valid=False,
            selected_iv=None,
            selected_provider=provider,
            issues=issues,
        )
    
    # Check IV rank bounds
    iv_rank_valid = True
    if vol_snapshot.iv_rank is not None:
        if not (config.volatility.iv_rank_min <= vol_snapshot.iv_rank <= config.volatility.iv_rank_max):
            iv_rank_valid = False
            issues.append(ValidationIssue(
                code="IV_RANK_OUT_OF_BOUNDS",
                severity=IssueSeverity.WARNING,
                message=f"IV rank {vol_snapshot.iv_rank:.2%} out of valid range",
                component="volatility",
                details={"iv_rank": vol_snapshot.iv_rank},
            ))
    
    return VolatilityValidationResult(
        is_valid=True,
        selected_iv=iv,
        selected_provider=provider,
        iv_by_provider={provider: iv},
        iv_rank_valid=iv_rank_valid,
        issues=issues,
    )


def validate_chain(
    chain_snapshot: Optional[OptionChainSnapshot],
    provider: str,
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> ChainValidationResult:
    """
    Validate an option chain snapshot.
    
    Checks:
    - Chain is present
    - Strikes are monotonic
    - bid <= ask for all options
    - Expirations are within valid DTE range
    - Minimum number of strikes
    """
    issues: List[ValidationIssue] = []
    
    if chain_snapshot is None:
        issues.append(ValidationIssue(
            code="CHAIN_MISSING",
            severity=IssueSeverity.WARNING,
            message=f"No chain data from {provider}",
            component="chain",
            details={"provider": provider},
        ))
        return ChainValidationResult(
            is_valid=False,
            selected_provider=None,
            issues=issues,
        )
    
    # Check strikes are monotonic
    strikes = chain_snapshot.strikes
    strikes_monotonic = True
    if len(strikes) > 1:
        sorted_strikes = sorted(strikes)
        if strikes != sorted_strikes:
            strikes_monotonic = False
            issues.append(ValidationIssue(
                code="STRIKES_NOT_MONOTONIC",
                severity=IssueSeverity.WARNING,
                message="Strikes are not in monotonic order",
                component="chain",
                details={"strikes_sample": strikes[:5]},
            ))
    
    # Check minimum strikes
    if len(strikes) < config.chain.min_strikes:
        issues.append(ValidationIssue(
            code="INSUFFICIENT_STRIKES",
            severity=IssueSeverity.BLOCKING,
            message=f"Only {len(strikes)} strikes, minimum required: {config.chain.min_strikes}",
            component="chain",
            details={"num_strikes": len(strikes), "min": config.chain.min_strikes},
        ))
        return ChainValidationResult(
            is_valid=False,
            selected_provider=provider,
            strikes_monotonic=strikes_monotonic,
            num_strikes=len(strikes),
            issues=issues,
        )
    
    # Check bid <= ask for all options
    bid_ask_valid = True
    bid_ask_violations = 0
    
    all_options = list(chain_snapshot.calls) + list(chain_snapshot.puts)
    for opt in all_options:
        if opt.bid > opt.ask:
            bid_ask_violations += 1
            bid_ask_valid = False
    
    if bid_ask_violations > 0:
        issues.append(ValidationIssue(
            code="BID_ASK_INVERTED",
            severity=IssueSeverity.WARNING,
            message=f"{bid_ask_violations} options have bid > ask",
            component="chain",
            details={"violations": bid_ask_violations},
        ))
    
    # Check expiration DTE
    expirations_valid = True
    today = date.today()
    dte = (chain_snapshot.expiration - today).days
    
    if dte < config.chain.min_dte:
        expirations_valid = False
        issues.append(ValidationIssue(
            code="DTE_TOO_LOW",
            severity=IssueSeverity.WARNING,
            message=f"Expiration {chain_snapshot.expiration} has only {dte} DTE",
            component="chain",
            details={"dte": dte, "min": config.chain.min_dte},
        ))
    
    if dte > config.chain.max_dte:
        expirations_valid = False
        issues.append(ValidationIssue(
            code="DTE_TOO_HIGH",
            severity=IssueSeverity.WARNING,
            message=f"Expiration {chain_snapshot.expiration} has {dte} DTE (max: {config.chain.max_dte})",
            component="chain",
            details={"dte": dte, "max": config.chain.max_dte},
        ))
    
    # Check both sides present
    if config.chain.require_both_sides:
        if len(chain_snapshot.calls) == 0 or len(chain_snapshot.puts) == 0:
            issues.append(ValidationIssue(
                code="MISSING_OPTION_SIDE",
                severity=IssueSeverity.BLOCKING,
                message="Chain missing calls or puts",
                component="chain",
                details={
                    "num_calls": len(chain_snapshot.calls),
                    "num_puts": len(chain_snapshot.puts),
                },
            ))
            return ChainValidationResult(
                is_valid=False,
                selected_provider=provider,
                strikes_monotonic=strikes_monotonic,
                bid_ask_valid=bid_ask_valid,
                num_strikes=len(strikes),
                issues=issues,
            )
    
    # Check if any blocking issues
    has_blocking = any(i.severity == IssueSeverity.BLOCKING for i in issues)
    
    return ChainValidationResult(
        is_valid=not has_blocking,
        selected_provider=provider,
        strikes_monotonic=strikes_monotonic,
        bid_ask_valid=bid_ask_valid,
        expirations_valid=expirations_valid,
        num_strikes=len(strikes),
        num_expirations=1,  # Single expiration per chain
        issues=issues,
    )


def validate_event(
    event_snapshot: Optional[EventSnapshot],
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> List[ValidationIssue]:
    """
    Validate event snapshot.
    
    Events are from a trusted source, so we just check for
    high-impact events that should block short premium strategies.
    """
    issues: List[ValidationIssue] = []
    
    if event_snapshot is None:
        issues.append(ValidationIssue(
            code="EVENTS_MISSING",
            severity=IssueSeverity.INFO,
            message="No event data available",
            component="event",
        ))
        return issues
    
    # Check for avoid_short_premium flag
    if event_snapshot.event_risk.value == "avoid_short_premium":
        issues.append(ValidationIssue(
            code="AVOID_SHORT_PREMIUM",
            severity=IssueSeverity.WARNING,
            message="High-impact event imminent - avoid short premium strategies",
            component="event",
            details={
                "event_risk": event_snapshot.event_risk.value,
                "has_high_impact_soon": event_snapshot.has_high_impact_soon,
            },
        ))
    
    return issues
