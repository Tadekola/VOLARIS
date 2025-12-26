"""
Trend Regime Classifier

Classifies the current market structure based on price action,
moving averages, and volatility expansion/contraction.
"""

from dataclasses import dataclass

from .config import RegimeConfig, DEFAULT_CONFIG
from .inputs import PriceHistory
from .models import TrendRegime


@dataclass(frozen=True)
class TrendClassification:
    """
    Result of trend regime classification.
    
    Includes the regime, confidence, risk multiplier, reasoning, and diagnostics.
    """
    
    regime: TrendRegime
    confidence: float
    risk_multiplier: float
    reasoning: str
    diagnostics: dict[str, any]


def calculate_sma(prices: tuple[float, ...], period: int) -> float:
    """
    Calculate Simple Moving Average.
    
    Args:
        prices: Price series (oldest first)
        period: Lookback period
        
    Returns:
        SMA value, or 0.0 if insufficient data
    """
    if len(prices) < period:
        return 0.0
    return sum(prices[-period:]) / period


def calculate_atr(
    highs: tuple[float, ...],
    lows: tuple[float, ...],
    closes: tuple[float, ...],
    period: int,
) -> float:
    """
    Calculate Average True Range.
    
    True Range = max(H-L, |H-Prev Close|, |L-Prev Close|)
    ATR = SMA of True Range over period
    
    Args:
        highs: High prices (oldest first)
        lows: Low prices (oldest first)  
        closes: Close prices (oldest first)
        period: ATR period
        
    Returns:
        ATR value, or 0.0 if insufficient data
    """
    if len(highs) < period + 1:
        return 0.0
    
    true_ranges = []
    for i in range(-period, 0):
        high = highs[i]
        low = lows[i]
        prev_close = closes[i - 1]
        
        tr = max(
            high - low,
            abs(high - prev_close),
            abs(low - prev_close),
        )
        true_ranges.append(tr)
    
    return sum(true_ranges) / len(true_ranges)


def calculate_price_range(
    highs: tuple[float, ...],
    lows: tuple[float, ...],
    lookback: int,
) -> tuple[float, float, float]:
    """
    Calculate price range over lookback period.
    
    Args:
        highs: High prices (oldest first)
        lows: Low prices (oldest first)
        lookback: Number of bars to consider
        
    Returns:
        Tuple of (range_high, range_low, range_midpoint)
    """
    if len(highs) < lookback:
        lookback = len(highs)
    
    range_high = max(highs[-lookback:])
    range_low = min(lows[-lookback:])
    midpoint = (range_high + range_low) / 2
    
    return range_high, range_low, midpoint


def classify_trend_regime(
    price_history: PriceHistory,
    config: RegimeConfig = DEFAULT_CONFIG,
) -> TrendClassification:
    """
    Classify the current trend regime.
    
    Decision Logic:
    1. Calculate moving averages (20, 50, 200)
    2. Determine MA alignment (bullish, bearish, mixed)
    3. Check ATR expansion/contraction
    4. Assess price position within recent range
    
    Classification Rules:
    - TRENDING_UP: Price > all MAs, MAs aligned (20 > 50 > 200)
    - TRENDING_DOWN: Price < all MAs, MAs aligned (20 < 50 < 200)
    - RANGE_BOUND: MAs flat/intertwined, price oscillating
    - TRANSITION: MA crossovers in progress, unclear direction
    
    Args:
        price_history: OHLC price data
        config: Threshold configuration
        
    Returns:
        TrendClassification with regime, confidence, and reasoning
    """
    thresholds = config.trend
    
    closes = price_history.closes
    highs = price_history.highs
    lows = price_history.lows
    current_price = price_history.latest_close
    
    reasons = []
    confidence_adjustments = []
    
    # Calculate moving averages
    ma_fast = calculate_sma(closes, thresholds.ma_fast)
    ma_medium = calculate_sma(closes, thresholds.ma_medium)
    ma_slow = calculate_sma(closes, thresholds.ma_slow)
    
    # Check for insufficient data
    has_all_mas = ma_fast > 0 and ma_medium > 0 and ma_slow > 0
    
    if not has_all_mas:
        # Fallback to simpler analysis with available MAs
        if ma_fast > 0 and ma_medium > 0:
            reasons.append(f"Insufficient data for 200 MA (have {len(closes)} bars)")
            confidence_adjustments.append(-config.confidence_penalty_insufficient_data)
        else:
            # Minimal data — return TRANSITION with low confidence
            return TrendClassification(
                regime=TrendRegime.TRANSITION,
                confidence=0.5,
                risk_multiplier=thresholds.risk_mult_transition,
                reasoning=f"Insufficient price history ({len(closes)} bars)",
                diagnostics={
                    "price_bars_available": len(closes),
                    "insufficient_data": True,
                },
            )
    
    # Calculate ATR metrics
    current_atr = calculate_atr(highs, lows, closes, thresholds.atr_period)
    
    # Calculate longer-term average ATR for comparison
    if len(closes) >= thresholds.atr_period * 3:
        # Use ATR from 2 periods ago as baseline
        baseline_atr = calculate_atr(
            highs[:-thresholds.atr_period],
            lows[:-thresholds.atr_period],
            closes[:-thresholds.atr_period],
            thresholds.atr_period,
        )
    else:
        baseline_atr = current_atr
    
    atr_ratio = current_atr / baseline_atr if baseline_atr > 0 else 1.0
    is_atr_expanding = atr_ratio >= thresholds.atr_expansion_threshold
    is_atr_contracting = atr_ratio <= thresholds.atr_contraction_threshold
    
    # Calculate price range
    range_high, range_low, _ = calculate_price_range(
        highs, lows, thresholds.range_lookback_days
    )
    range_size = range_high - range_low
    price_position_in_range = (
        (current_price - range_low) / range_size if range_size > 0 else 0.5
    )
    
    # Determine MA relationships
    price_above_fast = current_price > ma_fast
    price_above_medium = current_price > ma_medium
    price_above_slow = current_price > ma_slow if ma_slow > 0 else None
    
    mas_bullish_aligned = ma_fast > ma_medium > ma_slow if has_all_mas else ma_fast > ma_medium
    mas_bearish_aligned = ma_fast < ma_medium < ma_slow if has_all_mas else ma_fast < ma_medium
    
    # Classification logic
    if has_all_mas and price_above_fast and price_above_medium and price_above_slow and mas_bullish_aligned:
        # Clear uptrend
        regime = TrendRegime.TRENDING_UP
        risk_mult = thresholds.risk_mult_trending_up
        reasons.append("Price above all MAs")
        reasons.append("MAs in bullish alignment (20 > 50 > 200)")
        
        if is_atr_expanding:
            reasons.append("ATR expanding — trend strengthening")
            confidence = 0.90
        else:
            confidence = 0.85
            
    elif has_all_mas and not price_above_fast and not price_above_medium and not price_above_slow and mas_bearish_aligned:
        # Clear downtrend
        regime = TrendRegime.TRENDING_DOWN
        risk_mult = thresholds.risk_mult_trending_down
        reasons.append("Price below all MAs")
        reasons.append("MAs in bearish alignment (20 < 50 < 200)")
        
        if is_atr_expanding:
            reasons.append("ATR expanding — trend strengthening")
            confidence = 0.90
        else:
            confidence = 0.85
            
    elif is_atr_contracting and abs(price_position_in_range - 0.5) <= thresholds.range_bound_threshold:
        # Range-bound: low volatility, price near range center
        regime = TrendRegime.RANGE_BOUND
        risk_mult = thresholds.risk_mult_range_bound
        reasons.append(f"ATR contracting (ratio: {atr_ratio:.2f})")
        reasons.append(f"Price near range midpoint ({price_position_in_range:.0%} of range)")
        confidence = 0.80
        
    elif not mas_bullish_aligned and not mas_bearish_aligned:
        # MAs intertwined — transition or range
        if is_atr_contracting:
            regime = TrendRegime.RANGE_BOUND
            risk_mult = thresholds.risk_mult_range_bound
            reasons.append("MAs intertwined with low volatility")
            confidence = 0.70
        else:
            regime = TrendRegime.TRANSITION
            risk_mult = thresholds.risk_mult_transition
            reasons.append("MAs intertwined — unclear trend")
            reasons.append("Elevated volatility suggests regime change")
            confidence = 0.65
    else:
        # Mixed signals
        regime = TrendRegime.TRANSITION
        risk_mult = thresholds.risk_mult_transition
        reasons.append("Mixed MA and price signals")
        confidence = 0.60
        confidence_adjustments.append(-config.confidence_penalty_conflicting_signals)
    
    # Build diagnostics dict with computed metrics
    diagnostics = {
        "current_price": round(current_price, 2),
        "ma_20": round(ma_fast, 2) if ma_fast > 0 else None,
        "ma_50": round(ma_medium, 2) if ma_medium > 0 else None,
        "ma_200": round(ma_slow, 2) if ma_slow > 0 else None,
        "current_atr": round(current_atr, 4),
        "baseline_atr": round(baseline_atr, 4),
        "atr_ratio": round(atr_ratio, 4),
        "is_atr_expanding": is_atr_expanding,
        "is_atr_contracting": is_atr_contracting,
        "range_high": round(range_high, 2),
        "range_low": round(range_low, 2),
        "price_position_in_range": round(price_position_in_range, 4),
        "ma_alignment": "bullish" if mas_bullish_aligned else ("bearish" if mas_bearish_aligned else "mixed"),
        "price_above_fast_ma": price_above_fast,
        "price_above_medium_ma": price_above_medium,
        "price_above_slow_ma": price_above_slow,
    }
    
    # Apply confidence adjustments
    final_confidence = confidence + sum(confidence_adjustments)
    final_confidence = max(0.0, min(1.0, final_confidence))
    
    return TrendClassification(
        regime=regime,
        confidence=final_confidence,
        risk_multiplier=risk_mult,
        reasoning="; ".join(reasons),
        diagnostics=diagnostics,
    )
