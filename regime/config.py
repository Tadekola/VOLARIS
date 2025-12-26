"""
Configuration for Regime Detection Engine

All thresholds are defined here — no magic numbers in logic code.
These values are tunable and should be calibrated over time.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class VolatilityThresholds:
    """
    Thresholds for volatility regime classification.
    
    IV Rank and IV Percentile use similar thresholds but measure different things:
    - IV Rank: Where current IV sits in the 52-week high-low range
    - IV Percentile: What percentage of days had lower IV than today
    
    Term structure slope thresholds detect contango/backwardation.
    """
    
    # IV Rank thresholds (0.0 to 1.0)
    iv_rank_low: float = 0.20          # Below this = LOW_IV
    iv_rank_high: float = 0.50         # Above this = HIGH_IV  
    iv_rank_stressed: float = 0.80     # Above this = STRESSED_IV candidate
    
    # IV Percentile thresholds (0.0 to 1.0)
    iv_percentile_low: float = 0.20    # Below this = LOW_IV
    iv_percentile_high: float = 0.50   # Above this = HIGH_IV
    iv_percentile_stressed: float = 0.80  # Above this = STRESSED_IV candidate
    
    # Term structure slope thresholds
    # Negative slope = backwardation (stress indicator)
    term_structure_backwardation: float = -0.05  # Below this = backwardation signal
    term_structure_steep_backwardation: float = -0.10  # Severe stress signal
    
    # Risk multipliers by regime
    risk_mult_low_iv: float = 0.7      # Reduce credit strategy sizing
    risk_mult_normal_iv: float = 1.0   # Full sizing
    risk_mult_high_iv: float = 0.9     # Slight caution on credit
    risk_mult_stressed_iv: float = 0.5 # Defensive sizing


@dataclass(frozen=True)
class TrendThresholds:
    """
    Thresholds for trend regime classification.
    
    Uses moving average relationships and ATR for trend detection.
    """
    
    # Moving average periods
    ma_fast: int = 20
    ma_medium: int = 50
    ma_slow: int = 200
    
    # ATR period for volatility measurement
    atr_period: int = 14
    
    # Trend strength thresholds
    # Price must be X% above/below MA to confirm trend
    ma_trend_threshold: float = 0.02   # 2% above/below MA
    
    # ATR expansion threshold (current ATR vs average ATR)
    atr_expansion_threshold: float = 1.3   # 30% above average = expanding
    atr_contraction_threshold: float = 0.7  # 30% below average = contracting
    
    # Range-bound detection: price within X% of range midpoint
    range_bound_threshold: float = 0.15  # Within 15% of range center
    
    # Lookback for range calculation
    range_lookback_days: int = 20
    
    # Risk multipliers by regime
    risk_mult_range_bound: float = 1.0   # Ideal for neutral strategies
    risk_mult_trending_up: float = 0.9   # Slightly reduce neutral strategies
    risk_mult_trending_down: float = 0.7 # Reduce exposure in downtrends
    risk_mult_transition: float = 0.6    # Uncertainty = reduce exposure


@dataclass(frozen=True)
class EventRiskThresholds:
    """
    Thresholds for event risk classification.
    
    Determines how close to macro events we should reduce/avoid short premium.
    """
    
    # Days before high-impact event to avoid short premium
    avoid_premium_days: int = 2
    
    # Days before event to flag elevated risk
    elevated_risk_days: int = 5
    
    # Risk multipliers
    risk_mult_normal: float = 1.0
    risk_mult_elevated: float = 0.7
    risk_mult_avoid: float = 0.3  # Near-zero new positions


@dataclass(frozen=True)
class RegimeConfig:
    """
    Complete configuration for the Regime Detection Engine.
    
    This is the single source of truth for all thresholds.
    Override individual components as needed for testing or tuning.
    """
    
    volatility: VolatilityThresholds = VolatilityThresholds()
    trend: TrendThresholds = TrendThresholds()
    event_risk: EventRiskThresholds = EventRiskThresholds()
    
    # Minimum data requirements
    min_price_bars: int = 200        # Need 200 bars for slow MA
    min_iv_history: int = 20         # Minimum IV history for context
    
    # Confidence penalties
    confidence_penalty_insufficient_data: float = 0.2
    confidence_penalty_conflicting_signals: float = 0.15
    
    # Confidence weights for combining component confidences
    confidence_weight_vol: float = 0.40
    confidence_weight_trend: float = 0.40
    confidence_weight_event: float = 0.20
    
    # When event risk is elevated, shift weights
    confidence_weight_vol_elevated: float = 0.35
    confidence_weight_trend_elevated: float = 0.35
    confidence_weight_event_elevated: float = 0.30


# Default configuration instance
DEFAULT_CONFIG = RegimeConfig()
