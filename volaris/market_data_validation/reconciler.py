"""
Provider Reconciliation Logic

Compares data across providers, selects best source, handles fallbacks.
"""

from typing import List, Optional, Dict, Tuple

from volaris.market_data.models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
)

from .models import (
    ValidationIssue,
    IssueSeverity,
    PriceValidationResult,
    VolatilityValidationResult,
    ChainValidationResult,
)
from .config import ValidationConfig, DEFAULT_VALIDATION_CONFIG
from .validator import validate_price, validate_volatility, validate_chain


def reconcile_prices(
    prices_by_provider: Dict[str, PriceSnapshot],
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> PriceValidationResult:
    """
    Reconcile price data across multiple providers.
    
    Compares prices, detects divergence, selects best source.
    
    Args:
        prices_by_provider: Map of provider name to PriceSnapshot
        config: Validation configuration
    
    Returns:
        PriceValidationResult with reconciled data
    """
    all_issues: List[ValidationIssue] = []
    valid_prices: Dict[str, float] = {}
    
    # Validate each provider's data
    for provider, snapshot in prices_by_provider.items():
        result = validate_price(snapshot, provider, config)
        all_issues.extend(result.issues)
        
        if result.is_valid and result.selected_price is not None:
            valid_prices[provider] = result.selected_price
    
    # No valid prices
    if not valid_prices:
        all_issues.append(ValidationIssue(
            code="NO_VALID_PRICES",
            severity=IssueSeverity.BLOCKING,
            message="No valid price data from any provider",
            component="price",
        ))
        return PriceValidationResult(
            is_valid=False,
            selected_price=None,
            selected_provider=None,
            price_by_provider={},
            max_divergence_pct=0.0,
            score_contribution=0.0,
            issues=all_issues,
        )
    
    # Calculate divergence if multiple providers
    max_divergence_pct = 0.0
    if len(valid_prices) > 1:
        prices = list(valid_prices.values())
        avg_price = sum(prices) / len(prices)
        max_divergence = max(abs(p - avg_price) for p in prices)
        max_divergence_pct = (max_divergence / avg_price) * 100 if avg_price > 0 else 0
        
        # Check divergence threshold
        if max_divergence_pct > config.price.divergence_threshold_pct:
            all_issues.append(ValidationIssue(
                code="PRICE_DIVERGENCE",
                severity=IssueSeverity.WARNING,
                message=f"Price divergence {max_divergence_pct:.3f}% exceeds threshold {config.price.divergence_threshold_pct}%",
                component="price",
                details={
                    "divergence_pct": max_divergence_pct,
                    "threshold": config.price.divergence_threshold_pct,
                    "prices": valid_prices,
                },
            ))
    
    # Select provider by priority
    selected_provider = None
    selected_price = None
    
    for priority_provider in config.providers.price_priority:
        if priority_provider in valid_prices:
            selected_provider = priority_provider
            selected_price = valid_prices[priority_provider]
            break
    
    # Fallback to any valid provider
    if selected_provider is None and valid_prices:
        selected_provider = list(valid_prices.keys())[0]
        selected_price = valid_prices[selected_provider]
    
    # Calculate score contribution
    score = _calculate_price_score(
        valid_prices,
        max_divergence_pct,
        config,
    )
    
    return PriceValidationResult(
        is_valid=True,
        selected_price=selected_price,
        selected_provider=selected_provider,
        price_by_provider=valid_prices,
        max_divergence_pct=max_divergence_pct,
        score_contribution=score,
        issues=all_issues,
    )


def reconcile_volatility(
    vol_by_provider: Dict[str, VolatilitySnapshot],
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> VolatilityValidationResult:
    """
    Reconcile volatility data across multiple providers.
    
    Args:
        vol_by_provider: Map of provider name to VolatilitySnapshot
        config: Validation configuration
    
    Returns:
        VolatilityValidationResult with reconciled data
    """
    all_issues: List[ValidationIssue] = []
    valid_ivs: Dict[str, float] = {}
    iv_rank_valid = True
    
    # Validate each provider's data
    for provider, snapshot in vol_by_provider.items():
        result = validate_volatility(snapshot, provider, config)
        all_issues.extend(result.issues)
        
        if result.is_valid and result.selected_iv is not None:
            valid_ivs[provider] = result.selected_iv
            if not result.iv_rank_valid:
                iv_rank_valid = False
    
    # No valid volatility
    if not valid_ivs:
        all_issues.append(ValidationIssue(
            code="NO_VALID_VOLATILITY",
            severity=IssueSeverity.WARNING,
            message="No valid volatility data from any provider",
            component="volatility",
        ))
        return VolatilityValidationResult(
            is_valid=False,
            selected_iv=None,
            selected_provider=None,
            iv_by_provider={},
            score_contribution=0.0,
            issues=all_issues,
        )
    
    # Check IV divergence across providers
    if len(valid_ivs) > 1:
        ivs = list(valid_ivs.values())
        max_iv_diff = max(ivs) - min(ivs)
        
        if max_iv_diff > config.volatility.iv_divergence_threshold:
            all_issues.append(ValidationIssue(
                code="IV_DIVERGENCE",
                severity=IssueSeverity.WARNING,
                message=f"IV divergence {max_iv_diff:.2%} exceeds threshold",
                component="volatility",
                details={
                    "max_diff": max_iv_diff,
                    "threshold": config.volatility.iv_divergence_threshold,
                    "ivs": valid_ivs,
                },
            ))
    
    # Select provider by priority
    selected_provider = None
    selected_iv = None
    
    for priority_provider in config.providers.volatility_priority:
        if priority_provider in valid_ivs:
            selected_provider = priority_provider
            selected_iv = valid_ivs[priority_provider]
            break
    
    # Fallback
    if selected_provider is None and valid_ivs:
        selected_provider = list(valid_ivs.keys())[0]
        selected_iv = valid_ivs[selected_provider]
    
    # Calculate score
    score = _calculate_volatility_score(valid_ivs, iv_rank_valid, all_issues, config)
    
    return VolatilityValidationResult(
        is_valid=True,
        selected_iv=selected_iv,
        selected_provider=selected_provider,
        iv_by_provider=valid_ivs,
        iv_rank_valid=iv_rank_valid,
        score_contribution=score,
        issues=all_issues,
    )


def reconcile_chains(
    chains_by_provider: Dict[str, OptionChainSnapshot],
    config: ValidationConfig = DEFAULT_VALIDATION_CONFIG,
) -> Tuple[ChainValidationResult, Optional[OptionChainSnapshot]]:
    """
    Reconcile option chain data across providers.
    
    Args:
        chains_by_provider: Map of provider name to OptionChainSnapshot
        config: Validation configuration
    
    Returns:
        Tuple of (ChainValidationResult, selected chain or None)
    """
    all_issues: List[ValidationIssue] = []
    valid_chains: Dict[str, OptionChainSnapshot] = {}
    validation_results: Dict[str, ChainValidationResult] = {}
    
    # Validate each provider's chain
    for provider, chain in chains_by_provider.items():
        result = validate_chain(chain, provider, config)
        all_issues.extend(result.issues)
        validation_results[provider] = result
        
        if result.is_valid:
            valid_chains[provider] = chain
    
    # No valid chains
    if not valid_chains:
        all_issues.append(ValidationIssue(
            code="NO_VALID_CHAINS",
            severity=IssueSeverity.BLOCKING,
            message="No valid option chain data from any provider",
            component="chain",
        ))
        return ChainValidationResult(
            is_valid=False,
            selected_provider=None,
            score_contribution=0.0,
            issues=all_issues,
        ), None
    
    # Select provider by priority
    selected_provider = None
    selected_chain = None
    
    for priority_provider in config.providers.chain_priority:
        if priority_provider in valid_chains:
            selected_provider = priority_provider
            selected_chain = valid_chains[priority_provider]
            break
    
    # Fallback
    if selected_provider is None and valid_chains:
        selected_provider = list(valid_chains.keys())[0]
        selected_chain = valid_chains[selected_provider]
    
    # Get validation result for selected provider
    selected_result = validation_results.get(selected_provider)
    
    # Calculate score
    score = _calculate_chain_score(selected_result, len(valid_chains), config)
    
    # Build combined result
    combined_result = ChainValidationResult(
        is_valid=True,
        selected_provider=selected_provider,
        strikes_monotonic=selected_result.strikes_monotonic if selected_result else True,
        bid_ask_valid=selected_result.bid_ask_valid if selected_result else True,
        expirations_valid=selected_result.expirations_valid if selected_result else True,
        num_strikes=selected_result.num_strikes if selected_result else 0,
        num_expirations=selected_result.num_expirations if selected_result else 0,
        score_contribution=score,
        issues=all_issues,
    )
    
    return combined_result, selected_chain


def _calculate_price_score(
    valid_prices: Dict[str, float],
    max_divergence_pct: float,
    config: ValidationConfig,
) -> float:
    """Calculate price component score contribution."""
    max_score = config.scoring.price_agreement_weight
    
    if not valid_prices:
        return 0.0
    
    # Start with full score
    score = max_score
    
    # Reduce for divergence
    if max_divergence_pct > config.price.divergence_threshold_pct:
        # Proportional reduction based on how much over threshold
        over_threshold = max_divergence_pct - config.price.divergence_threshold_pct
        reduction = min(over_threshold * 10, max_score * 0.7)  # Max 70% reduction
        score -= reduction
    
    # Slight reduction for single provider
    if len(valid_prices) == 1:
        score -= max_score * 0.1  # 10% reduction
    
    return max(0.0, score)


def _calculate_volatility_score(
    valid_ivs: Dict[str, float],
    iv_rank_valid: bool,
    issues: List[ValidationIssue],
    config: ValidationConfig,
) -> float:
    """Calculate volatility component score contribution."""
    max_score = config.scoring.volatility_quality_weight
    
    if not valid_ivs:
        return 0.0
    
    score = max_score
    
    # Reduce for IV rank issues
    if not iv_rank_valid:
        score -= max_score * 0.15
    
    # Reduce for divergence warnings
    divergence_issues = [i for i in issues if i.code == "IV_DIVERGENCE"]
    if divergence_issues:
        score -= max_score * 0.2
    
    # Reduce for single provider
    if len(valid_ivs) == 1:
        score -= max_score * 0.1
    
    return max(0.0, score)


def _calculate_chain_score(
    result: Optional[ChainValidationResult],
    num_valid_chains: int,
    config: ValidationConfig,
) -> float:
    """Calculate chain component score contribution."""
    max_score = config.scoring.chain_integrity_weight
    
    if result is None or not result.is_valid:
        return 0.0
    
    score = max_score
    
    # Reduce for non-monotonic strikes
    if not result.strikes_monotonic:
        score -= max_score * 0.15
    
    # Reduce for bid/ask issues
    if not result.bid_ask_valid:
        score -= max_score * 0.2
    
    # Reduce for expiration issues
    if not result.expirations_valid:
        score -= max_score * 0.1
    
    # Reduce for low strike count
    if result.num_strikes < 10:
        score -= max_score * 0.1
    
    return max(0.0, score)


def calculate_provider_redundancy_score(
    contributing_providers: List[str],
    config: ValidationConfig,
) -> float:
    """Calculate provider redundancy score contribution."""
    max_score = config.scoring.provider_redundancy_weight
    num_providers = len(contributing_providers)
    
    if num_providers >= config.providers.min_providers_for_high:
        return max_score
    elif num_providers >= config.providers.min_providers_for_medium:
        return max_score * 0.7
    else:
        return 0.0
