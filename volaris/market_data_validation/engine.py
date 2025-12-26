"""
Market Data Validation Engine

Main entry point for validating and reconciling market data.
"""

from datetime import datetime
from typing import Dict, Optional, List

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)

from .models import (
    ConfidenceLevel,
    ValidationIssue,
    IssueSeverity,
    ValidatedMarketSnapshot,
)
from .config import ValidationConfig, DEFAULT_VALIDATION_CONFIG
from .validator import validate_event
from .reconciler import (
    reconcile_prices,
    reconcile_volatility,
    reconcile_chains,
    calculate_provider_redundancy_score,
)


def validate_market_data(
    symbol: str,
    prices_by_provider: Dict[str, PriceSnapshot],
    volatility_by_provider: Optional[Dict[str, VolatilitySnapshot]] = None,
    chains_by_provider: Optional[Dict[str, OptionChainSnapshot]] = None,
    event_snapshot: Optional[EventSnapshot] = None,
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> ValidatedMarketSnapshot:
    """
    Validate and reconcile market data from multiple providers.
    
    This is the main entry point for the validation layer.
    VOLARIS engines should ONLY consume ValidatedMarketSnapshot objects.
    
    Args:
        symbol: Underlying symbol
        prices_by_provider: Price snapshots keyed by provider name
        volatility_by_provider: Volatility snapshots keyed by provider name
        chains_by_provider: Chain snapshots keyed by provider name
        event_snapshot: Event snapshot (trusted source)
        config: Validation configuration
    
    Returns:
        ValidatedMarketSnapshot with confidence scoring and diagnostics
    """
    all_issues: List[ValidationIssue] = []
    warnings: List[str] = []
    blocking_issues: List[str] = []
    contributing_providers: List[str] = []
    
    timestamp = datetime.now()
    
    # Initialize defaults
    volatility_by_provider = volatility_by_provider or {}
    chains_by_provider = chains_by_provider or {}
    
    # Reconcile prices
    price_result = reconcile_prices(prices_by_provider, config)
    all_issues.extend(price_result.issues)
    
    if price_result.selected_provider:
        contributing_providers.append(price_result.selected_provider)
    
    # Build validated price snapshot
    validated_price = None
    if price_result.is_valid and price_result.selected_price is not None:
        # Get the original snapshot from the selected provider
        original_price = prices_by_provider.get(price_result.selected_provider)
        validated_price = original_price
    
    # Reconcile volatility
    vol_result = reconcile_volatility(volatility_by_provider, config)
    all_issues.extend(vol_result.issues)
    
    if vol_result.selected_provider and vol_result.selected_provider not in contributing_providers:
        contributing_providers.append(vol_result.selected_provider)
    
    # Build validated volatility snapshot
    validated_volatility = None
    if vol_result.is_valid and vol_result.selected_provider:
        validated_volatility = volatility_by_provider.get(vol_result.selected_provider)
    
    # Reconcile chains
    chain_result, validated_chain = reconcile_chains(chains_by_provider, config)
    all_issues.extend(chain_result.issues)
    
    if chain_result.selected_provider and chain_result.selected_provider not in contributing_providers:
        contributing_providers.append(chain_result.selected_provider)
    
    # Validate events
    event_issues = validate_event(event_snapshot, config)
    all_issues.extend(event_issues)
    
    # Collect warnings and blocking issues
    for issue in all_issues:
        if issue.severity == IssueSeverity.BLOCKING:
            blocking_issues.append(issue.message)
        elif issue.severity == IssueSeverity.WARNING:
            warnings.append(issue.message)
    
    # In strict mode, warnings become blocking
    if config.strict_mode:
        for warning in warnings:
            if warning not in blocking_issues:
                blocking_issues.append(f"[STRICT] {warning}")
    
    # Calculate confidence score
    confidence_score = _calculate_confidence_score(
        price_result,
        vol_result,
        chain_result,
        contributing_providers,
        config,
    )
    
    # Apply penalties for issues
    confidence_score = _apply_issue_penalties(confidence_score, all_issues)
    
    # Determine confidence level
    confidence_level = _score_to_level(confidence_score, config)
    
    # Build final snapshot
    return ValidatedMarketSnapshot(
        symbol=symbol,
        validation_timestamp=timestamp,
        price_snapshot=validated_price if not blocking_issues else None,
        volatility_snapshot=validated_volatility,
        option_chain_snapshot=validated_chain,
        event_snapshot=event_snapshot,
        confidence_level=confidence_level,
        confidence_score=confidence_score,
        contributing_providers=contributing_providers,
        price_validation=price_result,
        volatility_validation=vol_result,
        chain_validation=chain_result,
        warnings=warnings,
        blocking_issues=blocking_issues,
        all_issues=all_issues,
    )


def validate_single_provider(
    symbol: str,
    price: Optional[PriceSnapshot],
    volatility: Optional[VolatilitySnapshot] = None,
    chain: Optional[OptionChainSnapshot] = None,
    event: Optional[EventSnapshot] = None,
    provider: str = "unknown",
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> ValidatedMarketSnapshot:
    """
    Convenience function for validating data from a single provider.
    
    Args:
        symbol: Underlying symbol
        price: Price snapshot
        volatility: Volatility snapshot
        chain: Option chain snapshot
        event: Event snapshot
        provider: Provider name
        config: Validation configuration
    
    Returns:
        ValidatedMarketSnapshot
    """
    prices = {provider: price} if price else {}
    vols = {provider: volatility} if volatility else {}
    chains = {provider: chain} if chain else {}
    
    return validate_market_data(
        symbol=symbol,
        prices_by_provider=prices,
        volatility_by_provider=vols,
        chains_by_provider=chains,
        event_snapshot=event,
        config=config,
    )


def _calculate_confidence_score(
    price_result,
    vol_result,
    chain_result,
    contributing_providers: List[str],
    config: ValidationConfig,
) -> float:
    """Calculate total confidence score from components."""
    score = 0.0
    
    # Add component scores
    score += price_result.score_contribution
    score += vol_result.score_contribution
    score += chain_result.score_contribution
    
    # Add provider redundancy score
    score += calculate_provider_redundancy_score(contributing_providers, config)
    
    return min(100.0, score)


def _apply_issue_penalties(score: float, issues: List[ValidationIssue]) -> float:
    """Apply penalties for validation issues."""
    penalty = 0.0
    
    for issue in issues:
        if issue.severity == IssueSeverity.WARNING:
            penalty += 3.0  # 3 points per warning
        elif issue.severity == IssueSeverity.BLOCKING:
            penalty += 15.0  # 15 points per blocking issue
    
    return max(0.0, score - penalty)


def _score_to_level(score: float, config: ValidationConfig) -> ConfidenceLevel:
    """Convert numeric score to confidence level."""
    if score >= config.scoring.high_threshold:
        return ConfidenceLevel.HIGH
    elif score >= config.scoring.medium_threshold:
        return ConfidenceLevel.MEDIUM
    else:
        return ConfidenceLevel.LOW
