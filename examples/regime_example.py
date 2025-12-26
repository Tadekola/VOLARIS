"""
Regime Detection Engine Example

Demonstrates regime detection with mocked market data
for SPY under various market conditions.

Prints:
- Classifications (vol_regime, trend_regime, event_risk)
- Confidence breakdown (component + overall)
- Diagnostics summary (inputs + computed metrics)
"""

from datetime import date, timedelta

from volaris.regime import detect_regime, RegimeState
from volaris.regime.config import DEFAULT_CONFIG
from volaris.regime.inputs import (
    EventCalendar,
    IVData,
    MacroEvent,
    MacroEventType,
    MarketData,
    OHLCBar,
    PriceHistory,
    TermStructure,
)


def generate_mock_price_history(
    symbol: str,
    base_price: float,
    days: int,
    trend: str = "range",  # "up", "down", "range"
) -> PriceHistory:
    """
    Generate mock OHLC data for testing.
    
    Args:
        symbol: Ticker symbol
        base_price: Starting price
        days: Number of bars to generate
        trend: Price trend direction
    """
    import random
    random.seed(42)  # Reproducible
    
    bars = []
    price = base_price
    
    for i in range(days):
        # Trend component
        if trend == "up":
            drift = 0.001  # 0.1% daily drift up
        elif trend == "down":
            drift = -0.001
        else:
            drift = 0.0
        
        # Random daily move
        daily_return = drift + random.gauss(0, 0.01)
        price *= (1 + daily_return)
        
        # Generate OHLC
        daily_range = price * random.uniform(0.005, 0.015)
        open_price = price + random.uniform(-daily_range/2, daily_range/2)
        high = max(open_price, price) + random.uniform(0, daily_range/2)
        low = min(open_price, price) - random.uniform(0, daily_range/2)
        
        bar = OHLCBar(
            date=date.today() - timedelta(days=days - i - 1),
            open=round(open_price, 2),
            high=round(high, 2),
            low=round(low, 2),
            close=round(price, 2),
            volume=random.randint(50_000_000, 100_000_000),
        )
        bars.append(bar)
    
    return PriceHistory(symbol=symbol, bars=tuple(bars))


def create_scenario_1_normal_conditions() -> MarketData:
    """
    Scenario 1: Normal market conditions
    - Normal IV
    - Range-bound price action
    - No upcoming events
    """
    symbol = "SPY"
    today = date.today()
    
    price_history = generate_mock_price_history(
        symbol=symbol,
        base_price=450.0,
        days=250,
        trend="range",
    )
    
    iv_data = IVData(
        symbol=symbol,
        current_iv=0.18,
        iv_rank=0.35,
        iv_percentile=0.40,
        iv_history=tuple([0.16 + i * 0.001 for i in range(20)]),
    )
    
    term_structure = TermStructure(
        symbol=symbol,
        front_month_iv=0.17,
        back_month_iv=0.19,
        front_month_dte=30,
        back_month_dte=60,
    )
    
    event_calendar = EventCalendar(events=[])
    
    return MarketData(
        as_of_date=today,
        price_history=price_history,
        iv_data=iv_data,
        term_structure=term_structure,
        event_calendar=event_calendar,
    )


def create_scenario_2_high_iv_uptrend() -> MarketData:
    """
    Scenario 2: High IV with uptrend
    - Elevated IV rank/percentile
    - Clear uptrend
    - FOMC coming in 3 days
    """
    symbol = "SPY"
    today = date.today()
    
    price_history = generate_mock_price_history(
        symbol=symbol,
        base_price=420.0,
        days=250,
        trend="up",
    )
    
    iv_data = IVData(
        symbol=symbol,
        current_iv=0.28,
        iv_rank=0.65,
        iv_percentile=0.70,
        iv_history=tuple([0.20 + i * 0.002 for i in range(20)]),
    )
    
    term_structure = TermStructure(
        symbol=symbol,
        front_month_iv=0.28,
        back_month_iv=0.26,
        front_month_dte=30,
        back_month_dte=60,
    )
    
    event_calendar = EventCalendar(
        events=[
            MacroEvent(
                event_type=MacroEventType.FOMC,
                event_date=today + timedelta(days=3),
                is_high_impact=True,
            )
        ]
    )
    
    return MarketData(
        as_of_date=today,
        price_history=price_history,
        iv_data=iv_data,
        term_structure=term_structure,
        event_calendar=event_calendar,
    )


def create_scenario_3_stressed_iv_downtrend() -> MarketData:
    """
    Scenario 3: Stressed conditions
    - Very high IV with backwardation
    - Downtrend
    - CPI tomorrow
    """
    symbol = "SPY"
    today = date.today()
    
    price_history = generate_mock_price_history(
        symbol=symbol,
        base_price=480.0,
        days=250,
        trend="down",
    )
    
    iv_data = IVData(
        symbol=symbol,
        current_iv=0.38,
        iv_rank=0.85,
        iv_percentile=0.90,
        iv_history=tuple([0.22 + i * 0.005 for i in range(20)]),
    )
    
    term_structure = TermStructure(
        symbol=symbol,
        front_month_iv=0.42,
        back_month_iv=0.36,
        front_month_dte=30,
        back_month_dte=60,
    )
    
    event_calendar = EventCalendar(
        events=[
            MacroEvent(
                event_type=MacroEventType.CPI,
                event_date=today + timedelta(days=1),
                is_high_impact=True,
            )
        ]
    )
    
    return MarketData(
        as_of_date=today,
        price_history=price_history,
        iv_data=iv_data,
        term_structure=term_structure,
        event_calendar=event_calendar,
    )


def print_regime_state(regime: RegimeState, scenario_name: str) -> None:
    """Pretty print a RegimeState with confidence breakdown and diagnostics."""
    print(f"\n{'='*70}")
    print(f"SCENARIO: {scenario_name}")
    print(f"{'='*70}")
    print(f"Symbol: {regime.symbol}")
    print(f"Timestamp: {regime.timestamp.isoformat()}")
    
    # Classifications
    print(f"\n{'─'*70}")
    print("CLASSIFICATIONS")
    print(f"{'─'*70}")
    print(f"  Volatility Regime: {regime.vol_regime.value.upper()}")
    print(f"  Trend Regime:      {regime.trend_regime.value.upper()}")
    print(f"  Event Risk:        {regime.event_risk.value.upper()}")
    
    # Risk Multipliers
    print(f"\n{'─'*70}")
    print("RISK MULTIPLIERS")
    print(f"{'─'*70}")
    for key, value in regime.risk_multipliers.items():
        print(f"  {key:10s}: {value:.2f}")
    
    # Confidence Breakdown
    print(f"\n{'─'*70}")
    print("CONFIDENCE BREAKDOWN")
    print(f"{'─'*70}")
    conf = regime.confidence
    print(f"  Volatility Confidence: {conf.vol_confidence:.0%}")
    print(f"  Trend Confidence:      {conf.trend_confidence:.0%}")
    print(f"  Event Confidence:      {conf.event_confidence:.0%}")
    print("  ─────────────────────────────")
    print(f"  Overall Confidence:    {conf.overall_confidence:.0%}")
    print("\n  Weights Used:")
    for key, weight in conf.weights_used.items():
        print(f"    {key}: {weight:.0%}")
    
    # Diagnostics Summary
    print(f"\n{'─'*70}")
    print("DIAGNOSTICS SUMMARY")
    print(f"{'─'*70}")
    diag = regime.diagnostics
    
    print("\n  [Inputs Summary]")
    for key, value in diag.inputs_summary.items():
        print(f"    {key}: {value}")
    
    print("\n  [Volatility Metrics]")
    for key, value in diag.volatility_metrics.items():
        print(f"    {key}: {value}")
    
    print("\n  [Trend Metrics]")
    for key, value in diag.trend_metrics.items():
        print(f"    {key}: {value}")
    
    print("\n  [Event Metrics]")
    for key, value in diag.event_metrics.items():
        print(f"    {key}: {value}")
    
    # Reasoning
    print(f"\n{'─'*70}")
    print("REASONING")
    print(f"{'─'*70}")
    print(f"  [Volatility] {diag.volatility_reasoning}")
    print(f"  [Trend]      {diag.trend_reasoning}")
    print(f"  [Event]      {diag.event_reasoning}")
    
    # Flags
    print(f"\n{'─'*70}")
    print("FLAGS")
    print(f"{'─'*70}")
    print(f"  Allows Short Premium: {regime.allows_short_premium}")
    print(f"  Is High Stress:       {regime.is_high_stress}")


def main() -> None:
    """Run all scenarios."""
    print("\n" + "="*60)
    print("VOLARIS REGIME DETECTION ENGINE - EXAMPLE SCENARIOS")
    print("="*60)
    
    scenarios = [
        ("Normal Conditions", create_scenario_1_normal_conditions),
        ("High IV + Uptrend + FOMC", create_scenario_2_high_iv_uptrend),
        ("Stressed IV + Downtrend + CPI", create_scenario_3_stressed_iv_downtrend),
    ]
    
    for name, create_fn in scenarios:
        market_data = create_fn()
        regime_state = detect_regime(market_data, config=DEFAULT_CONFIG)
        print_regime_state(regime_state, name)


if __name__ == "__main__":
    main()
