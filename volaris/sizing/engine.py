"""
Position Sizing Engine

Main entry point for sizing trades based on portfolio state and risk limits.
"""

import sys
import os
import math
from datetime import datetime
from typing import Union
from dataclasses import dataclass

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import RegimeState
from volaris.permissions import PermissionState, StrategyType
from volaris.strategies.iron_condor.models import StrategyCandidate

from .models import (
    PortfolioSnapshot,
    SizedTradeIntent,
    SizingRejection,
    SizingDiagnostics,
    RejectionReason,
)
from .config import SizingConfig, DEFAULT_SIZING_CONFIG


# Type alias for sizing result
SizingResult = Union[SizedTradeIntent, SizingRejection]


def _get_strategy_type_enum(strategy_type_str: str) -> StrategyType:
    """Convert strategy type string to enum."""
    mapping = {
        "iron_condor": StrategyType.IRON_CONDOR,
        "broken_wing_butterfly": StrategyType.BROKEN_WING_BUTTERFLY,
        "calendar_diagonal": StrategyType.CALENDAR_DIAGONAL,
        "directional_debit_spread": StrategyType.DIRECTIONAL_DEBIT_SPREAD,
    }
    return mapping.get(strategy_type_str)


def _generate_candidate_id(candidate: StrategyCandidate) -> str:
    """Generate a unique ID for a candidate."""
    return (
        f"{candidate.underlying}_{candidate.strategy_type}_"
        f"{candidate.expiration.isoformat()}_{id(candidate)}"
    )


def _calculate_per_contract_risk(candidate: StrategyCandidate, config: SizingConfig) -> float:
    """Calculate the maximum loss per contract in dollars."""
    # max_loss from candidate is per-share, multiply by contract multiplier
    return candidate.max_loss * config.contracts.contract_multiplier


def _get_bucket_max_alloc(
    permission_state: PermissionState,
    strategy_type: StrategyType,
    config: SizingConfig,
) -> float:
    """Get maximum allocation percentage for a strategy bucket."""
    constraints = permission_state.get_constraints(strategy_type)
    if constraints:
        return constraints.max_alloc_pct
    return config.risk_limits.default_strategy_bucket_pct


def _apply_confidence_adjustment(
    base_risk_pct: float,
    regime_state: RegimeState,
    config: SizingConfig,
) -> tuple[float, bool, list[str]]:
    """
    Apply confidence-based risk adjustments.
    
    Returns: (adjusted_risk_pct, was_adjusted, warnings)
    """
    confidence = regime_state.confidence.overall_confidence
    warnings = []
    
    if confidence < config.confidence.very_low_confidence_threshold:
        adjusted = base_risk_pct * config.confidence.very_low_confidence_risk_multiplier
        warnings.append(
            f"Very low confidence ({confidence:.1%}): risk reduced to "
            f"{config.confidence.very_low_confidence_risk_multiplier:.0%}"
        )
        return (adjusted, True, warnings)
    
    if confidence < config.confidence.low_confidence_threshold:
        adjusted = base_risk_pct * config.confidence.low_confidence_risk_multiplier
        warnings.append(
            f"Low confidence ({confidence:.1%}): risk reduced to "
            f"{config.confidence.low_confidence_risk_multiplier:.0%}"
        )
        return (adjusted, True, warnings)
    
    return (base_risk_pct, False, warnings)


def _apply_regime_multiplier(
    risk_pct: float,
    regime_state: RegimeState,
    config: SizingConfig,
) -> tuple[float, float]:
    """
    Apply regime risk multiplier.
    
    Returns: (adjusted_risk_pct, multiplier_used)
    """
    if not config.apply_regime_multipliers:
        return (risk_pct, 1.0)
    
    multiplier = regime_state.risk_multipliers.get("overall", 1.0)
    return (risk_pct * multiplier, multiplier)


def size_trade(
    candidate: StrategyCandidate,
    permission_state: PermissionState,
    regime_state: RegimeState,
    portfolio: PortfolioSnapshot,
    config: SizingConfig = DEFAULT_SIZING_CONFIG,
) -> SizingResult:
    """
    Size a trade for a given StrategyCandidate.
    
    Args:
        candidate: The strategy candidate to size
        permission_state: Current permission state from Phase 2
        regime_state: Current regime state from Phase 1
        portfolio: Current portfolio snapshot
        config: Sizing configuration
    
    Returns:
        SizedTradeIntent if approved, SizingRejection if rejected
    """
    candidate_id = _generate_candidate_id(candidate)
    strategy_type_str = candidate.strategy_type
    strategy_type_enum = _get_strategy_type_enum(strategy_type_str)
    equity = portfolio.account_equity
    warnings = []
    
    # Validate candidate
    if candidate.max_loss <= 0:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.INVALID_CANDIDATE,
            reason_details="Candidate has invalid max_loss <= 0",
            requested_risk=0,
            available_capacity=0,
        )
    
    # Check strategy is allowed
    if strategy_type_enum is None or not permission_state.is_allowed(strategy_type_enum):
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.STRATEGY_NOT_ALLOWED,
            reason_details=f"Strategy '{strategy_type_str}' is not permitted",
            requested_risk=0,
            available_capacity=0,
        )
    
    # Check minimum confidence
    if regime_state.confidence.overall_confidence < config.confidence.min_confidence_threshold:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.CONFIDENCE_TOO_LOW,
            reason_details=(
                f"Confidence {regime_state.confidence.overall_confidence:.1%} below "
                f"minimum {config.confidence.min_confidence_threshold:.1%}"
            ),
            requested_risk=0,
            available_capacity=0,
        )
    
    # Check max concurrent trades
    constraints = permission_state.get_constraints(strategy_type_enum)
    if constraints:
        bucket = portfolio.get_bucket_risk(strategy_type_str)
        if bucket and bucket.open_positions >= constraints.max_concurrent_trades:
            return SizingRejection(
                strategy_type=strategy_type_str,
                candidate_id=candidate_id,
                reason=RejectionReason.MAX_CONCURRENT_REACHED,
                reason_details=(
                    f"Already at max concurrent trades ({constraints.max_concurrent_trades}) "
                    f"for {strategy_type_str}"
                ),
                requested_risk=0,
                available_capacity=0,
            )
    
    # Calculate base allowed risk
    base_risk_pct = config.risk_limits.base_max_risk_per_trade_pct
    
    # Apply confidence adjustment
    adjusted_risk_pct, confidence_adjusted, conf_warnings = _apply_confidence_adjustment(
        base_risk_pct, regime_state, config
    )
    warnings.extend(conf_warnings)
    
    # Apply regime multiplier
    adjusted_risk_pct, regime_multiplier = _apply_regime_multiplier(
        adjusted_risk_pct, regime_state, config
    )
    regime_adjusted = regime_multiplier != 1.0
    
    # Clamp to min/max
    adjusted_risk_pct = max(
        config.risk_limits.min_risk_per_trade_pct,
        min(config.risk_limits.max_risk_per_trade_pct, adjusted_risk_pct)
    )
    
    # Convert to dollars
    allowed_risk_dollars = equity * adjusted_risk_pct
    
    # Check portfolio-level capacity
    max_portfolio_risk = equity * config.risk_limits.max_portfolio_risk_pct
    remaining_portfolio = max_portfolio_risk - portfolio.current_open_risk
    portfolio_cap_binding = False
    
    if remaining_portfolio <= 0:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.PORTFOLIO_RISK_EXCEEDED,
            reason_details=(
                f"Portfolio risk at {portfolio.current_open_risk_pct:.1%}, "
                f"max is {config.risk_limits.max_portfolio_risk_pct:.1%}"
            ),
            requested_risk=allowed_risk_dollars,
            available_capacity=0,
        )
    
    if allowed_risk_dollars > remaining_portfolio:
        allowed_risk_dollars = remaining_portfolio
        portfolio_cap_binding = True
        warnings.append(
            f"Portfolio cap binding: reduced to ${remaining_portfolio:.2f} remaining"
        )
    
    # Check strategy bucket capacity
    bucket = portfolio.get_bucket_risk(strategy_type_str)
    # Use bucket's max_alloc_pct if available, otherwise get from permission state
    if bucket and bucket.max_alloc_pct > 0:
        bucket_max_pct = bucket.max_alloc_pct
    else:
        bucket_max_pct = _get_bucket_max_alloc(permission_state, strategy_type_enum, config)
    bucket_max_dollars = equity * bucket_max_pct
    bucket_current = bucket.current_risk if bucket else 0.0
    bucket_remaining = bucket_max_dollars - bucket_current
    bucket_cap_binding = False
    
    if bucket_remaining <= 0:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.BUCKET_CAPACITY_EXCEEDED,
            reason_details=(
                f"Strategy bucket '{strategy_type_str}' at capacity "
                f"(${bucket_current:.2f} of ${bucket_max_dollars:.2f})"
            ),
            requested_risk=allowed_risk_dollars,
            available_capacity=0,
        )
    
    if allowed_risk_dollars > bucket_remaining:
        allowed_risk_dollars = bucket_remaining
        bucket_cap_binding = True
        warnings.append(
            f"Bucket cap binding: reduced to ${bucket_remaining:.2f} remaining"
        )
    
    # Calculate per-contract risk
    per_contract_risk = _calculate_per_contract_risk(candidate, config)
    
    if per_contract_risk <= 0:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.INVALID_CANDIDATE,
            reason_details="Per-contract risk is zero or negative",
            requested_risk=allowed_risk_dollars,
            available_capacity=allowed_risk_dollars,
        )
    
    # Calculate contracts
    raw_contracts = allowed_risk_dollars / per_contract_risk
    
    if config.contracts.round_contracts_down:
        contracts = int(math.floor(raw_contracts))
    else:
        contracts = int(round(raw_contracts))
    
    # Apply limits
    contracts = max(0, min(config.contracts.max_contracts, contracts))
    
    # Check minimum contracts
    if contracts < config.contracts.min_contracts:
        return SizingRejection(
            strategy_type=strategy_type_str,
            candidate_id=candidate_id,
            reason=RejectionReason.INSUFFICIENT_RISK_BUDGET,
            reason_details=(
                f"Allowed risk ${allowed_risk_dollars:.2f} insufficient for "
                f"{config.contracts.min_contracts} contract(s) at "
                f"${per_contract_risk:.2f}/contract"
            ),
            requested_risk=per_contract_risk * config.contracts.min_contracts,
            available_capacity=allowed_risk_dollars,
        )
    
    # Calculate final values
    total_max_loss = contracts * per_contract_risk
    percent_of_equity = total_max_loss / equity if equity > 0 else 0
    
    # Check for portfolio risk warning
    if portfolio.current_open_risk_pct > config.risk_limits.portfolio_risk_warning_pct:
        warnings.append(
            f"Portfolio risk elevated: {portfolio.current_open_risk_pct:.1%}"
        )
    
    # Build diagnostics
    diagnostics = SizingDiagnostics(
        base_risk_pct=base_risk_pct,
        adjusted_risk_pct=adjusted_risk_pct,
        allowed_risk_dollars=allowed_risk_dollars,
        per_contract_risk=per_contract_risk,
        raw_contracts=raw_contracts,
        regime_adjustment_applied=regime_adjusted,
        regime_multiplier=regime_multiplier,
        confidence_reduction_applied=confidence_adjusted,
        portfolio_cap_binding=portfolio_cap_binding,
        bucket_cap_binding=bucket_cap_binding,
        warnings=tuple(warnings),
    )
    
    return SizedTradeIntent(
        strategy_type=strategy_type_str,
        candidate_id=candidate_id,
        underlying=candidate.underlying,
        contracts=contracts,
        per_contract_max_loss=per_contract_risk,
        total_max_loss=total_max_loss,
        percent_of_equity=percent_of_equity,
        risk_bucket=strategy_type_str,
        diagnostics=diagnostics,
    )


def size_multiple_trades(
    candidates: list[StrategyCandidate],
    permission_state: PermissionState,
    regime_state: RegimeState,
    portfolio: PortfolioSnapshot,
    config: SizingConfig = DEFAULT_SIZING_CONFIG,
) -> list[SizingResult]:
    """
    Size multiple trades, respecting cumulative capacity constraints.
    
    Processes candidates in order, updating capacity as trades are sized.
    """
    results = []
    
    # Track cumulative risk as we size
    cumulative_portfolio_risk = portfolio.current_open_risk
    bucket_risks = {
        k: v.current_risk for k, v in portfolio.strategy_buckets.items()
    }
    bucket_positions = {
        k: v.open_positions for k, v in portfolio.strategy_buckets.items()
    }
    
    for candidate in candidates:
        # Create updated portfolio view for this candidate
        updated_buckets = {}
        for k, v in portfolio.strategy_buckets.items():
            from .models import StrategyBucketRisk
            updated_buckets[k] = StrategyBucketRisk(
                strategy_type=v.strategy_type,
                current_risk=bucket_risks.get(k, v.current_risk),
                current_risk_pct=bucket_risks.get(k, v.current_risk) / portfolio.account_equity,
                open_positions=bucket_positions.get(k, v.open_positions),
                max_alloc_pct=v.max_alloc_pct,
            )
        
        updated_portfolio = PortfolioSnapshot(
            account_equity=portfolio.account_equity,
            current_open_risk=cumulative_portfolio_risk,
            strategy_buckets=updated_buckets,
            timestamp=portfolio.timestamp,
        )
        
        result = size_trade(candidate, permission_state, regime_state, updated_portfolio, config)
        results.append(result)
        
        # Update cumulative tracking if approved
        if isinstance(result, SizedTradeIntent):
            cumulative_portfolio_risk += result.total_max_loss
            bucket_key = candidate.strategy_type
            bucket_risks[bucket_key] = bucket_risks.get(bucket_key, 0) + result.total_max_loss
            bucket_positions[bucket_key] = bucket_positions.get(bucket_key, 0) + 1
    
    return results
