"""
Regime Detection Engine Orchestrator

Combines volatility, trend, and event risk classifiers to produce
an authoritative RegimeState that downstream engines must obey.
"""

from datetime import datetime

from .config import RegimeConfig, DEFAULT_CONFIG
from .event_risk import evaluate_event_risk
from .inputs import MarketData
from .models import ConfidenceBreakdown, RegimeDiagnostics, RegimeState
from .trend import classify_trend_regime
from .volatility import classify_volatility_regime


def detect_regime(
    market_data: MarketData,
    config: RegimeConfig = DEFAULT_CONFIG,
) -> RegimeState:
    """
    Main entry point for regime detection.
    
    Orchestrates the three sub-classifiers and combines their outputs
    into a unified RegimeState with overall risk multipliers.
    
    The overall risk multiplier is computed as:
        overall = vol_mult * trend_mult * event_mult
    
    This multiplicative approach ensures that any high-risk condition
    significantly reduces position sizing.
    
    Args:
        market_data: Complete market data snapshot
        config: Threshold configuration
        
    Returns:
        RegimeState with all classifications, confidence breakdown, and diagnostics
    """
    # Run sub-classifiers
    vol_classification = classify_volatility_regime(
        iv_data=market_data.iv_data,
        term_structure=market_data.term_structure,
        config=config,
    )
    
    trend_classification = classify_trend_regime(
        price_history=market_data.price_history,
        config=config,
    )
    
    event_classification = evaluate_event_risk(
        event_calendar=market_data.event_calendar,
        as_of_date=market_data.as_of_date,
        config=config,
    )
    
    # Compute combined risk multiplier
    vol_mult = vol_classification.risk_multiplier
    trend_mult = trend_classification.risk_multiplier
    event_mult = event_classification.risk_multiplier
    
    overall_mult = vol_mult * trend_mult * event_mult
    overall_mult = min(1.0, overall_mult)  # Cap at 1.0 (no leverage)
    
    risk_multipliers = {
        "vol": vol_mult,
        "trend": trend_mult,
        "event": event_mult,
        "overall": overall_mult,
    }
    
    # Compute combined confidence using config-driven weights
    is_event_elevated = event_classification.risk_level.value != "normal"
    
    if is_event_elevated:
        weights = {
            "vol": config.confidence_weight_vol_elevated,
            "trend": config.confidence_weight_trend_elevated,
            "event": config.confidence_weight_event_elevated,
        }
    else:
        weights = {
            "vol": config.confidence_weight_vol,
            "trend": config.confidence_weight_trend,
            "event": config.confidence_weight_event,
        }
    
    overall_confidence = (
        vol_classification.confidence * weights["vol"]
        + trend_classification.confidence * weights["trend"]
        + event_classification.confidence * weights["event"]
    )
    
    confidence_breakdown = ConfidenceBreakdown(
        vol_confidence=vol_classification.confidence,
        trend_confidence=trend_classification.confidence,
        event_confidence=event_classification.confidence,
        overall_confidence=overall_confidence,
        weights_used=weights,
    )
    
    # Build inputs summary for diagnostics
    inputs_summary = {
        "symbol": market_data.symbol,
        "as_of_date": market_data.as_of_date.isoformat(),
        "price_bars_count": len(market_data.price_history.bars),
        "latest_close": market_data.price_history.latest_close,
        "current_iv": market_data.iv_data.current_iv,
        "iv_rank": market_data.iv_data.iv_rank,
        "iv_percentile": market_data.iv_data.iv_percentile,
        "term_structure_slope": round(market_data.term_structure.slope, 4),
        "events_in_calendar": len(market_data.event_calendar.events),
    }
    
    # Build RegimeDiagnostics
    diagnostics = RegimeDiagnostics(
        inputs_summary=inputs_summary,
        volatility_metrics=vol_classification.diagnostics,
        trend_metrics=trend_classification.diagnostics,
        event_metrics=event_classification.diagnostics,
        volatility_reasoning=vol_classification.reasoning,
        trend_reasoning=trend_classification.reasoning,
        event_reasoning=event_classification.reasoning,
    )
    
    return RegimeState(
        symbol=market_data.symbol,
        timestamp=datetime.now(),
        vol_regime=vol_classification.regime,
        trend_regime=trend_classification.regime,
        event_risk=event_classification.risk_level,
        risk_multipliers=risk_multipliers,
        confidence=confidence_breakdown,
        diagnostics=diagnostics,
    )
