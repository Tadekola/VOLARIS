"""
Volatility Regime Classifier

Classifies the current volatility environment based on IV metrics
and term structure to determine appropriate strategy selection.
"""

from dataclasses import dataclass

from .config import RegimeConfig, DEFAULT_CONFIG
from .inputs import IVData, TermStructure
from .models import VolatilityRegime


@dataclass(frozen=True)
class VolatilityClassification:
    """
    Result of volatility regime classification.
    
    Includes the regime, confidence, risk multiplier, reasoning, and diagnostics.
    """
    
    regime: VolatilityRegime
    confidence: float
    risk_multiplier: float
    reasoning: str
    diagnostics: dict[str, any]


def classify_volatility_regime(
    iv_data: IVData,
    term_structure: TermStructure,
    config: RegimeConfig = DEFAULT_CONFIG,
) -> VolatilityClassification:
    """
    Classify the current volatility regime.
    
    Decision Logic:
    1. Check for STRESSED_IV first (highest priority)
       - High IV Rank/Percentile AND backwardated term structure
    2. Then check HIGH_IV
       - Elevated IV Rank/Percentile, normal term structure
    3. Then check LOW_IV
       - Low IV Rank/Percentile
    4. Default to NORMAL_IV
    
    Args:
        iv_data: Current IV metrics (rank, percentile, history)
        term_structure: Front vs back month IV
        config: Threshold configuration
        
    Returns:
        VolatilityClassification with regime, confidence, reasoning, and diagnostics
    """
    thresholds = config.volatility
    
    iv_rank = iv_data.iv_rank
    iv_percentile = iv_data.iv_percentile
    current_iv = iv_data.current_iv
    slope = term_structure.slope
    
    reasons = []
    
    # Compute key signals
    is_high_rank = iv_rank >= thresholds.iv_rank_stressed
    is_high_percentile = iv_percentile >= thresholds.iv_percentile_stressed
    is_backwardated = slope <= thresholds.term_structure_backwardation
    is_severely_backwardated = slope <= thresholds.term_structure_steep_backwardation
    
    # Build diagnostics dict with computed metrics
    diagnostics = {
        "current_iv": round(current_iv, 4),
        "iv_rank": round(iv_rank, 4),
        "iv_percentile": round(iv_percentile, 4),
        "term_structure_slope": round(slope, 4),
        "front_month_iv": round(term_structure.front_month_iv, 4),
        "back_month_iv": round(term_structure.back_month_iv, 4),
        "is_backwardated": is_backwardated,
        "is_severely_backwardated": is_severely_backwardated,
    }
    
    if (is_high_rank or is_high_percentile) and is_backwardated:
        regime = VolatilityRegime.STRESSED_IV
        risk_mult = thresholds.risk_mult_stressed_iv
        
        reasons.append(f"IV Rank {iv_rank:.0%} >= {thresholds.iv_rank_stressed:.0%}")
        reasons.append(f"Term structure backwardated (slope: {slope:.1%})")
        
        if is_severely_backwardated:
            confidence = 0.95
            reasons.append("Severe backwardation confirms stress")
        else:
            confidence = 0.85
            
    elif iv_rank >= thresholds.iv_rank_high or iv_percentile >= thresholds.iv_percentile_high:
        regime = VolatilityRegime.HIGH_IV
        risk_mult = thresholds.risk_mult_high_iv
        
        if iv_rank >= thresholds.iv_rank_high:
            reasons.append(f"IV Rank {iv_rank:.0%} >= {thresholds.iv_rank_high:.0%}")
        if iv_percentile >= thresholds.iv_percentile_high:
            reasons.append(f"IV Percentile {iv_percentile:.0%} >= {thresholds.iv_percentile_high:.0%}")
        
        if iv_rank >= thresholds.iv_rank_high and iv_percentile >= thresholds.iv_percentile_high:
            confidence = 0.90
            reasons.append("Both IV Rank and Percentile confirm HIGH_IV")
        else:
            confidence = 0.75
            
    elif iv_rank <= thresholds.iv_rank_low and iv_percentile <= thresholds.iv_percentile_low:
        regime = VolatilityRegime.LOW_IV
        risk_mult = thresholds.risk_mult_low_iv
        
        reasons.append(f"IV Rank {iv_rank:.0%} <= {thresholds.iv_rank_low:.0%}")
        reasons.append(f"IV Percentile {iv_percentile:.0%} <= {thresholds.iv_percentile_low:.0%}")
        confidence = 0.90
        
    elif iv_rank <= thresholds.iv_rank_low or iv_percentile <= thresholds.iv_percentile_low:
        regime = VolatilityRegime.LOW_IV
        risk_mult = thresholds.risk_mult_low_iv
        
        if iv_rank <= thresholds.iv_rank_low:
            reasons.append(f"IV Rank {iv_rank:.0%} <= {thresholds.iv_rank_low:.0%}")
        if iv_percentile <= thresholds.iv_percentile_low:
            reasons.append(f"IV Percentile {iv_percentile:.0%} <= {thresholds.iv_percentile_low:.0%}")
        reasons.append("Metrics not fully aligned — reduced confidence")
        confidence = 0.70
        
    else:
        regime = VolatilityRegime.NORMAL_IV
        risk_mult = thresholds.risk_mult_normal_iv
        
        reasons.append(f"IV Rank {iv_rank:.0%} in normal range")
        reasons.append(f"IV Percentile {iv_percentile:.0%} in normal range")
        confidence = 0.85
    
    return VolatilityClassification(
        regime=regime,
        confidence=confidence,
        risk_multiplier=risk_mult,
        reasoning="; ".join(reasons),
        diagnostics=diagnostics,
    )
