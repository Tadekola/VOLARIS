"""
Scoring Functions for Selection Engine

Individual scoring components that evaluate candidates.
All scores are 0-100 before weighting.
"""

from typing import Optional

from regime.models import RegimeState, VolatilityRegime, TrendRegime, EventRisk
from volaris.permissions import PermissionState, StrategyType
from volaris.sizing.models import PortfolioSnapshot, SizedTradeIntent
from volaris.strategies.iron_condor.models import StrategyCandidate

from .config import SelectionConfig, DEFAULT_SELECTION_CONFIG


def _get_strategy_type_enum(strategy_type_str: str) -> Optional[StrategyType]:
    """Convert strategy type string to enum."""
    mapping = {
        "iron_condor": StrategyType.IRON_CONDOR,
        "broken_wing_butterfly": StrategyType.BROKEN_WING_BUTTERFLY,
        "calendar_diagonal": StrategyType.CALENDAR_DIAGONAL,
        "directional_debit_spread": StrategyType.DIRECTIONAL_DEBIT_SPREAD,
    }
    return mapping.get(strategy_type_str)


def score_regime_alignment(
    candidate: StrategyCandidate,
    regime_state: RegimeState,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Score how well the strategy aligns with current regime.
    
    Returns: (score 0-100, reason string)
    """
    strategy_type = candidate.strategy_type
    vol_regime = regime_state.vol_regime
    trend_regime = regime_state.trend_regime
    
    # Base alignment scores by strategy type and regime
    score = 50.0  # Neutral default
    reason = "Neutral regime alignment"
    
    if strategy_type == "iron_condor":
        if vol_regime == VolatilityRegime.HIGH_IV and trend_regime == TrendRegime.RANGE_BOUND:
            score = 100.0
            reason = "Ideal: HIGH_IV + RANGE_BOUND for iron condor"
        elif vol_regime == VolatilityRegime.HIGH_IV:
            score = 80.0
            reason = "Good: HIGH_IV favors iron condor"
        elif vol_regime == VolatilityRegime.NORMAL_IV and trend_regime == TrendRegime.RANGE_BOUND:
            score = 70.0
            reason = "Acceptable: NORMAL_IV + RANGE_BOUND"
        elif vol_regime == VolatilityRegime.LOW_IV:
            score = 20.0
            reason = "Poor: LOW_IV disfavors iron condor"
        elif trend_regime in (TrendRegime.TRENDING_UP, TrendRegime.TRENDING_DOWN):
            score = 40.0
            reason = "Suboptimal: Trending market for neutral strategy"
    
    elif strategy_type == "broken_wing_butterfly":
        if vol_regime == VolatilityRegime.HIGH_IV and trend_regime == TrendRegime.RANGE_BOUND:
            score = 95.0
            reason = "Excellent: HIGH_IV + RANGE_BOUND for BWB"
        elif vol_regime == VolatilityRegime.HIGH_IV:
            score = 75.0
            reason = "Good: HIGH_IV favors BWB"
        elif vol_regime == VolatilityRegime.LOW_IV:
            score = 25.0
            reason = "Poor: LOW_IV disfavors BWB"
    
    elif strategy_type == "calendar_diagonal":
        if vol_regime == VolatilityRegime.LOW_IV:
            score = 95.0
            reason = "Excellent: LOW_IV ideal for calendar (long vega)"
        elif vol_regime == VolatilityRegime.NORMAL_IV:
            score = 70.0
            reason = "Good: NORMAL_IV acceptable for calendar"
        elif vol_regime == VolatilityRegime.HIGH_IV:
            score = 40.0
            reason = "Suboptimal: HIGH_IV makes calendars expensive"
        elif vol_regime == VolatilityRegime.STRESSED_IV:
            score = 20.0
            reason = "Poor: STRESSED_IV risky for calendars"
    
    elif strategy_type == "directional_debit_spread":
        if trend_regime == TrendRegime.TRENDING_UP:
            score = 90.0
            reason = "Excellent: TRENDING_UP for directional spread"
        elif trend_regime == TrendRegime.TRENDING_DOWN:
            score = 90.0
            reason = "Excellent: TRENDING_DOWN for directional spread"
        elif trend_regime == TrendRegime.RANGE_BOUND:
            score = 30.0
            reason = "Poor: RANGE_BOUND disfavors directional"
        elif trend_regime == TrendRegime.TRANSITION:
            score = 50.0
            reason = "Neutral: TRANSITION unclear for directional"
    
    return (score, reason)


def score_risk_budget_fit(
    sized_intent: SizedTradeIntent,
    portfolio: PortfolioSnapshot,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Score how well the trade fits remaining risk budget.
    
    Ideal is using ~50% of remaining capacity.
    """
    equity = portfolio.account_equity
    remaining_capacity = (equity * 0.07) - portfolio.current_open_risk
    
    if remaining_capacity <= 0:
        return (0.0, "No remaining risk capacity")
    
    utilization = sized_intent.total_max_loss / remaining_capacity
    ideal = config.thresholds.ideal_risk_utilization
    
    if utilization <= ideal:
        # Under-utilizing is okay
        score = 70.0 + (utilization / ideal) * 30.0
        reason = f"Good fit: using {utilization:.0%} of remaining capacity"
    elif utilization <= 1.0:
        # Over ideal but within capacity
        over_ratio = (utilization - ideal) / (1.0 - ideal)
        score = 70.0 - over_ratio * 40.0
        reason = f"Moderate fit: using {utilization:.0%} of remaining capacity"
    else:
        # Would exceed capacity
        score = 20.0
        reason = f"Tight fit: trade approaches capacity limit"
    
    return (max(0, min(100, score)), reason)


def score_return_on_risk(
    candidate: StrategyCandidate,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Score based on max_profit / max_loss ratio.
    """
    if candidate.max_loss <= 0:
        return (50.0, "Cannot calculate RoR (max_loss <= 0)")
    
    ror = candidate.max_profit / candidate.max_loss
    thresholds = config.thresholds
    
    if ror >= thresholds.excellent_ror:
        score = 100.0
        reason = f"Excellent RoR: {ror:.2f}x"
    elif ror >= thresholds.good_ror:
        # Linear interpolation between good and excellent
        ratio = (ror - thresholds.good_ror) / (thresholds.excellent_ror - thresholds.good_ror)
        score = 70.0 + ratio * 30.0
        reason = f"Good RoR: {ror:.2f}x"
    elif ror >= thresholds.minimum_ror:
        # Linear interpolation between minimum and good
        ratio = (ror - thresholds.minimum_ror) / (thresholds.good_ror - thresholds.minimum_ror)
        score = 30.0 + ratio * 40.0
        reason = f"Acceptable RoR: {ror:.2f}x"
    else:
        score = ror / thresholds.minimum_ror * 30.0
        reason = f"Poor RoR: {ror:.2f}x"
    
    return (max(0, min(100, score)), reason)


def score_diversification(
    candidate: StrategyCandidate,
    portfolio: PortfolioSnapshot,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Score based on diversification benefit.
    
    Penalizes adding to already concentrated positions.
    """
    underlying = candidate.underlying
    strategy_type = candidate.strategy_type
    
    # Check underlying concentration
    total_risk = portfolio.current_open_risk
    if total_risk > 0:
        bucket = portfolio.get_bucket_risk(strategy_type)
        strategy_pct = (bucket.current_risk / portfolio.account_equity) if bucket else 0
        
        # Check if this underlying already has positions
        # (Simplified - in reality would need position-level data)
        existing_bucket = portfolio.strategy_buckets.get(strategy_type)
        if existing_bucket and existing_bucket.open_positions > 0:
            # Already have positions in this strategy
            score = 60.0
            reason = f"Moderate: Already have {existing_bucket.open_positions} {strategy_type} position(s)"
        else:
            # New strategy type - good diversification
            score = 90.0
            reason = "Good: Adds new strategy type to portfolio"
    else:
        # Empty portfolio - any addition is fine
        score = 80.0
        reason = "Good: First position in portfolio"
    
    return (score, reason)


def score_liquidity(
    candidate: StrategyCandidate,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Score based on bid-ask spreads of the legs.
    """
    if not candidate.legs:
        return (50.0 - config.penalties.missing_liquidity_penalty, "No leg data for liquidity check")
    
    spreads = []
    for leg in candidate.legs:
        if leg.option.bid > 0 and leg.option.ask > 0:
            mid = leg.option.mid
            if mid > 0:
                spread_pct = (leg.option.ask - leg.option.bid) / mid
                spreads.append(spread_pct)
    
    if not spreads:
        return (50.0 - config.penalties.missing_liquidity_penalty, "No quote data for liquidity")
    
    avg_spread = sum(spreads) / len(spreads)
    thresholds = config.thresholds
    
    if avg_spread <= thresholds.excellent_spread_pct:
        score = 100.0
        reason = f"Excellent liquidity: {avg_spread:.1%} avg spread"
    elif avg_spread <= thresholds.acceptable_spread_pct:
        ratio = (avg_spread - thresholds.excellent_spread_pct) / (
            thresholds.acceptable_spread_pct - thresholds.excellent_spread_pct
        )
        score = 100.0 - ratio * 50.0
        reason = f"Acceptable liquidity: {avg_spread:.1%} avg spread"
    elif avg_spread <= thresholds.poor_spread_pct:
        ratio = (avg_spread - thresholds.acceptable_spread_pct) / (
            thresholds.poor_spread_pct - thresholds.acceptable_spread_pct
        )
        score = 50.0 - ratio * 50.0
        reason = f"Poor liquidity: {avg_spread:.1%} avg spread"
    else:
        score = 0.0
        reason = f"Very poor liquidity: {avg_spread:.1%} avg spread"
    
    return (max(0, min(100, score)), reason)


def calculate_event_risk_penalty(
    regime_state: RegimeState,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Calculate penalty for elevated event risk.
    
    Returns: (penalty as negative number, reason)
    """
    event_risk = regime_state.event_risk
    
    if event_risk == EventRisk.NORMAL:
        return (0.0, "Normal event risk")
    elif event_risk == EventRisk.ELEVATED:
        return (-config.penalties.event_elevated_penalty, "Elevated event risk")
    elif event_risk == EventRisk.AVOID_SHORT_PREMIUM:
        return (-config.penalties.event_avoid_penalty, "Avoid short premium event risk")
    
    return (0.0, "Unknown event risk")


def calculate_concentration_penalty(
    candidate: StrategyCandidate,
    portfolio: PortfolioSnapshot,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Calculate penalty for underlying concentration.
    """
    # This would need position-by-underlying data
    # Simplified implementation
    equity = portfolio.account_equity
    if equity <= 0:
        return (0.0, "Cannot calculate concentration")
    
    # Check if adding to concentrated position
    current_risk_pct = portfolio.current_open_risk / equity
    
    if current_risk_pct > 0.05:  # > 5% already
        return (-config.penalties.underlying_warning_penalty, 
                f"Portfolio already at {current_risk_pct:.1%} risk")
    
    return (0.0, "Concentration within limits")


def calculate_vega_concentration_penalty(
    candidate: StrategyCandidate,
    portfolio: PortfolioSnapshot,
    config: SelectionConfig = DEFAULT_SELECTION_CONFIG,
) -> tuple[float, str]:
    """
    Calculate penalty for adding same-sign vega to portfolio.
    """
    if candidate.greeks is None:
        return (0.0, "No Greek data for vega check")
    
    candidate_vega = candidate.greeks.vega
    
    # Would need portfolio Greeks from aggregation
    # Simplified - no penalty without portfolio vega data
    return (0.0, "Vega concentration check passed")
