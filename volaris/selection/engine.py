"""
Scoring & Selection Engine

Main entry point for evaluating, scoring, and selecting top trade recommendations.
"""

import sys
import os
from typing import Union

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import RegimeState
from volaris.permissions import PermissionState, StrategyType
from volaris.sizing.models import PortfolioSnapshot, SizedTradeIntent, SizingRejection
from volaris.sizing import size_trade, SizingConfig, DEFAULT_SIZING_CONFIG
from volaris.strategies.iron_condor.models import StrategyCandidate

from .models import ScoreBreakdown, TradeRecommendation, TopNRecommendations
from .config import SelectionConfig, DEFAULT_SELECTION_CONFIG
from .scorer import (
    score_regime_alignment,
    score_risk_budget_fit,
    score_return_on_risk,
    score_diversification,
    score_liquidity,
    calculate_event_risk_penalty,
    calculate_concentration_penalty,
    calculate_vega_concentration_penalty,
)


def _get_strategy_type_enum(strategy_type_str: str) -> StrategyType:
    """Convert strategy type string to enum."""
    mapping = {
        "iron_condor": StrategyType.IRON_CONDOR,
        "broken_wing_butterfly": StrategyType.BROKEN_WING_BUTTERFLY,
        "calendar_diagonal": StrategyType.CALENDAR_DIAGONAL,
        "directional_debit_spread": StrategyType.DIRECTIONAL_DEBIT_SPREAD,
    }
    return mapping.get(strategy_type_str)


def _calculate_weighted_score(
    breakdown: ScoreBreakdown,
    config: SelectionConfig,
) -> float:
    """Calculate final weighted score from breakdown."""
    weights = config.weights
    
    weighted = (
        breakdown.regime_alignment * weights.regime_alignment +
        breakdown.risk_budget_fit * weights.risk_budget_fit +
        breakdown.return_on_risk * weights.return_on_risk +
        breakdown.diversification * weights.diversification +
        breakdown.liquidity * weights.liquidity +
        100.0 * weights.base_score  # Base score for allowed strategies
    )
    
    # Apply penalties
    final = weighted + breakdown.total_penalties
    
    return max(0.0, min(100.0, final))


def _score_candidate(
    candidate: StrategyCandidate,
    sized_intent: SizedTradeIntent,
    regime_state: RegimeState,
    portfolio: PortfolioSnapshot,
    config: SelectionConfig,
) -> tuple[ScoreBreakdown, list[str]]:
    """
    Calculate all score components for a candidate.
    
    Returns: (ScoreBreakdown, list of reasons)
    """
    reasons = []
    
    # Regime alignment
    regime_score, regime_reason = score_regime_alignment(candidate, regime_state, config)
    reasons.append(f"Regime: {regime_reason}")
    
    # Risk budget fit
    budget_score, budget_reason = score_risk_budget_fit(sized_intent, portfolio, config)
    reasons.append(f"Budget: {budget_reason}")
    
    # Return on risk
    ror_score, ror_reason = score_return_on_risk(candidate, config)
    reasons.append(f"RoR: {ror_reason}")
    
    # Diversification
    div_score, div_reason = score_diversification(candidate, portfolio, config)
    reasons.append(f"Diversification: {div_reason}")
    
    # Liquidity
    liq_score, liq_reason = score_liquidity(candidate, config)
    reasons.append(f"Liquidity: {liq_reason}")
    
    # Penalties
    event_penalty, event_reason = calculate_event_risk_penalty(regime_state, config)
    if event_penalty < 0:
        reasons.append(f"Penalty: {event_reason}")
    
    conc_penalty, conc_reason = calculate_concentration_penalty(candidate, portfolio, config)
    if conc_penalty < 0:
        reasons.append(f"Penalty: {conc_reason}")
    
    vega_penalty, vega_reason = calculate_vega_concentration_penalty(candidate, portfolio, config)
    if vega_penalty < 0:
        reasons.append(f"Penalty: {vega_reason}")
    
    breakdown = ScoreBreakdown(
        regime_alignment=regime_score,
        risk_budget_fit=budget_score,
        return_on_risk=ror_score,
        diversification=div_score,
        liquidity=liq_score,
        event_risk_penalty=event_penalty,
        concentration_penalty=conc_penalty,
        vega_concentration_penalty=vega_penalty,
    )
    
    return (breakdown, reasons)


def select_top_trades(
    candidates_by_strategy: dict[str, list[StrategyCandidate]],
    regime_state: RegimeState,
    permission_state: PermissionState,
    portfolio: PortfolioSnapshot,
    selection_config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
    sizing_config: SizingConfig = DEFAULT_SIZING_CONFIG,
) -> TopNRecommendations:
    """
    Evaluate, score, and select top N trade recommendations.
    
    Args:
        candidates_by_strategy: Dict mapping strategy type to list of candidates
        regime_state: Current regime state from Phase 1
        permission_state: Current permission state from Phase 2
        portfolio: Current portfolio snapshot from Phase 5
        selection_config: Selection configuration
        sizing_config: Sizing configuration for Phase 4
    
    Returns:
        TopNRecommendations with ranked recommendations
    """
    all_recommendations: list[TradeRecommendation] = []
    rejected_summary: dict[str, int] = {}
    total_candidates = 0
    
    # Track cumulative portfolio state for sizing
    cumulative_risk = portfolio.current_open_risk
    
    # Flatten all candidates
    all_candidates = []
    for strategy_type, candidates in candidates_by_strategy.items():
        for candidate in candidates:
            all_candidates.append(candidate)
    
    total_candidates = len(all_candidates)
    
    # First pass: attempt sizing for all candidates
    sized_candidates = []
    
    for candidate in all_candidates:
        strategy_type_enum = _get_strategy_type_enum(candidate.strategy_type)
        
        # Check if strategy is allowed
        if strategy_type_enum is None or not permission_state.is_allowed(strategy_type_enum):
            reason = "strategy_not_allowed"
            rejected_summary[reason] = rejected_summary.get(reason, 0) + 1
            continue
        
        # Attempt sizing
        sizing_result = size_trade(
            candidate,
            permission_state,
            regime_state,
            portfolio,
            sizing_config,
        )
        
        if isinstance(sizing_result, SizingRejection):
            reason = sizing_result.reason.value
            rejected_summary[reason] = rejected_summary.get(reason, 0) + 1
            
            if selection_config.include_rejected_in_results:
                # Include rejected with score 0
                breakdown = ScoreBreakdown(
                    regime_alignment=0,
                    risk_budget_fit=0,
                    return_on_risk=0,
                    diversification=0,
                    liquidity=0,
                    event_risk_penalty=0,
                    concentration_penalty=0,
                    vega_concentration_penalty=0,
                )
                rec = TradeRecommendation(
                    candidate=candidate,
                    sizing_result=sizing_result,
                    total_score=0.0,
                    score_breakdown=breakdown,
                    reasons=(f"Sizing rejected: {sizing_result.reason_details}",),
                    warnings=(),
                )
                all_recommendations.append(rec)
            continue
        
        # Sizing passed - add to scoring list
        sized_candidates.append((candidate, sizing_result))
    
    # Second pass: score all sized candidates
    for candidate, sized_intent in sized_candidates:
        breakdown, reasons = _score_candidate(
            candidate,
            sized_intent,
            regime_state,
            portfolio,
            selection_config,
        )
        
        total_score = _calculate_weighted_score(breakdown, selection_config)
        
        # Generate warnings
        warnings = []
        if breakdown.event_risk_penalty < 0:
            warnings.append("Trade during elevated event risk")
        if breakdown.concentration_penalty < 0:
            warnings.append("Adds to concentrated position")
        if sized_intent.diagnostics.portfolio_cap_binding:
            warnings.append("Limited by portfolio risk cap")
        if sized_intent.diagnostics.bucket_cap_binding:
            warnings.append("Limited by strategy bucket cap")
        
        rec = TradeRecommendation(
            candidate=candidate,
            sizing_result=sized_intent,
            total_score=total_score,
            score_breakdown=breakdown,
            reasons=tuple(reasons),
            warnings=tuple(warnings),
        )
        all_recommendations.append(rec)
    
    # Sort by score descending
    all_recommendations.sort(key=lambda r: r.total_score, reverse=True)
    
    # Filter by minimum score and select top N
    qualified = [
        r for r in all_recommendations
        if r.total_score >= selection_config.min_score_threshold and r.is_approved
    ]
    
    top_n = qualified[:selection_config.top_n]
    
    # Assign ranks
    ranked_recommendations = []
    for i, rec in enumerate(top_n, 1):
        ranked_rec = TradeRecommendation(
            candidate=rec.candidate,
            sizing_result=rec.sizing_result,
            total_score=rec.total_score,
            score_breakdown=rec.score_breakdown,
            reasons=rec.reasons,
            warnings=rec.warnings,
            rank=i,
        )
        ranked_recommendations.append(ranked_rec)
    
    # Calculate portfolio impact
    total_recommended_risk = sum(
        r.sizing_result.total_max_loss
        for r in ranked_recommendations
        if r.is_approved
    )
    
    portfolio_risk_after = portfolio.current_open_risk + total_recommended_risk
    max_portfolio_risk = portfolio.account_equity * 0.07
    capacity_remaining = max_portfolio_risk - portfolio_risk_after
    
    return TopNRecommendations(
        recommendations=tuple(ranked_recommendations),
        rejected_summary=rejected_summary,
        total_candidates_evaluated=total_candidates,
        portfolio_risk_before=portfolio.current_open_risk,
        portfolio_risk_after=portfolio_risk_after,
        portfolio_capacity_remaining=max(0, capacity_remaining),
    )
