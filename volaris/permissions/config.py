"""
Configuration for Strategy Permissioning Engine

All thresholds, caps, and matrix definitions are defined here.
No magic numbers in logic code — everything is config-driven.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class StrategyDefaultCaps:
    """
    Default risk caps for each strategy type.
    
    These are the baseline values used when a strategy is fully allowed.
    Actual caps may be reduced based on regime conditions.
    """
    
    # Iron Condor defaults
    ic_max_risk_per_trade: float = 0.015       # 1.5% per trade
    ic_max_concurrent: int = 3
    ic_max_alloc: float = 0.20                 # 20% of portfolio
    
    # Broken Wing Butterfly defaults
    bwb_max_risk_per_trade: float = 0.015      # 1.5% per trade
    bwb_max_concurrent: int = 2
    bwb_max_alloc: float = 0.15                # 15% of portfolio
    
    # Calendar/Diagonal defaults
    cal_max_risk_per_trade: float = 0.02       # 2% per trade
    cal_max_concurrent: int = 3
    cal_max_alloc: float = 0.20                # 20% of portfolio
    
    # Directional Debit Spread defaults
    debit_max_risk_per_trade: float = 0.02     # 2% per trade
    debit_max_concurrent: int = 4
    debit_max_alloc: float = 0.25              # 25% of portfolio


@dataclass(frozen=True)
class PortfolioDefaultCaps:
    """
    Default portfolio-level risk caps.
    
    These may be adjusted based on regime conditions.
    """
    
    max_total_risk: float = 0.08               # 8% total portfolio risk
    max_short_premium_risk: float = 0.05       # 5% short premium exposure
    max_long_premium_risk: float = 0.05        # 5% long premium exposure


@dataclass(frozen=True)
class RegimeMultipliers:
    """
    Multipliers applied to caps based on regime conditions.
    
    Values < 1.0 reduce caps; values = 1.0 leave unchanged.
    """
    
    # Volatility regime multipliers
    low_iv_short_premium: float = 0.0          # Block short premium in low IV
    low_iv_long_premium: float = 1.0           # Full long premium in low IV
    normal_iv_short_premium: float = 1.0
    normal_iv_long_premium: float = 1.0
    high_iv_short_premium: float = 1.0         # Full short premium in high IV
    high_iv_long_premium: float = 0.6          # Reduce long premium (expensive vega)
    stressed_iv_all: float = 0.3               # Defensive across the board
    
    # Trend regime multipliers for short premium
    range_bound_short_premium: float = 1.0     # Ideal for short premium
    trending_short_premium: float = 0.3        # Heavily cap short premium in trends
    transition_all: float = 0.5                # Reduce everything in transition
    
    # Event risk multipliers
    elevated_event_short_premium: float = 0.5  # Reduce short premium pre-event
    avoid_event_short_premium: float = 0.0     # Block short premium before events
    elevated_event_long_premium: float = 0.8   # Slight reduction for long premium
    avoid_event_long_premium: float = 0.7      # Reduced long premium before events


@dataclass(frozen=True)
class ConfidenceGateConfig:
    """
    Configuration for confidence-based gating.
    
    When regime confidence is low, we reduce exposure.
    """
    
    min_regime_confidence: float = 0.6         # Below this, apply gate
    allocation_reduction_multiplier: float = 0.6  # Reduce alloc by this factor
    concurrent_trades_divisor: int = 2         # Divide max concurrent by this


@dataclass(frozen=True)
class MatrixEntry:
    """
    A single entry in the permission matrix.
    
    Defines multipliers for each strategy type under a specific regime combination.
    """
    
    # Strategy-specific multipliers (0.0 = blocked, 1.0 = full)
    iron_condor: float = 1.0
    broken_wing_butterfly: float = 1.0
    calendar_diagonal: float = 1.0
    directional_debit_spread: float = 1.0
    
    # Portfolio cap adjustments
    total_risk_mult: float = 1.0
    short_premium_risk_mult: float = 1.0
    long_premium_risk_mult: float = 1.0
    
    # Notes for this combination
    notes: tuple[str, ...] = field(default_factory=tuple)


# Pre-defined matrix entries for common regime combinations
# Key format: "{vol_regime}|{trend_regime}|{event_risk}"

PERMISSION_MATRIX: dict[str, MatrixEntry] = {
    # ==================== LOW_IV ====================
    # Low IV favors long premium, blocks short premium
    
    "LOW_IV|RANGE_BOUND|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=1.0,
        directional_debit_spread=1.0,
        total_risk_mult=0.9,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=1.0,
        notes=("LOW_IV blocks short premium — premium too cheap",),
    ),
    "LOW_IV|RANGE_BOUND|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.8,
        directional_debit_spread=0.8,
        total_risk_mult=0.8,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.8,
        notes=("LOW_IV blocks short premium", "Elevated event reduces long premium"),
    ),
    "LOW_IV|RANGE_BOUND|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.7,
        directional_debit_spread=0.7,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.7,
        notes=("LOW_IV + event risk — conservative long premium only",),
    ),
    
    "LOW_IV|TRENDING_UP|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.8,
        directional_debit_spread=1.0,
        total_risk_mult=0.9,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=1.0,
        notes=("LOW_IV + trend favors directional debit spreads",),
    ),
    "LOW_IV|TRENDING_UP|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.6,
        directional_debit_spread=0.8,
        total_risk_mult=0.8,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.8,
        notes=("LOW_IV + trend + event — reduced sizing",),
    ),
    "LOW_IV|TRENDING_UP|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.5,
        directional_debit_spread=0.7,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.7,
        notes=("Event risk — minimal new positions",),
    ),
    
    "LOW_IV|TRENDING_DOWN|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.8,
        directional_debit_spread=1.0,
        total_risk_mult=0.85,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=1.0,
        notes=("LOW_IV + downtrend favors bearish debit spreads",),
    ),
    "LOW_IV|TRENDING_DOWN|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.6,
        directional_debit_spread=0.8,
        total_risk_mult=0.75,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.8,
        notes=("Downtrend + event — defensive posture",),
    ),
    "LOW_IV|TRENDING_DOWN|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.5,
        directional_debit_spread=0.7,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.7,
        notes=("Defensive — event + downtrend",),
    ),
    
    "LOW_IV|TRANSITION|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.5,
        directional_debit_spread=0.5,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.7,
        notes=("Transition regime — reduce exposure, wait for clarity",),
    ),
    "LOW_IV|TRANSITION|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.4,
        directional_debit_spread=0.4,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.6,
        notes=("Transition + event — very conservative",),
    ),
    "LOW_IV|TRANSITION|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.3,
        directional_debit_spread=0.3,
        total_risk_mult=0.5,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.5,
        notes=("Minimal new positions — unclear regime + event",),
    ),
    
    # ==================== NORMAL_IV ====================
    # Normal IV allows balanced approach
    
    "NORMAL_IV|RANGE_BOUND|NORMAL": MatrixEntry(
        iron_condor=1.0,
        broken_wing_butterfly=1.0,
        calendar_diagonal=1.0,
        directional_debit_spread=1.0,
        total_risk_mult=1.0,
        short_premium_risk_mult=1.0,
        long_premium_risk_mult=1.0,
        notes=("Ideal conditions — all strategies available",),
    ),
    "NORMAL_IV|RANGE_BOUND|ELEVATED": MatrixEntry(
        iron_condor=0.6,
        broken_wing_butterfly=0.6,
        calendar_diagonal=1.0,
        directional_debit_spread=1.0,
        total_risk_mult=0.9,
        short_premium_risk_mult=0.6,
        long_premium_risk_mult=1.0,
        notes=("Reduce short premium ahead of event",),
    ),
    "NORMAL_IV|RANGE_BOUND|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.8,
        directional_debit_spread=0.8,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.8,
        notes=("Event imminent — no short premium",),
    ),
    
    "NORMAL_IV|TRENDING_UP|NORMAL": MatrixEntry(
        iron_condor=0.4,
        broken_wing_butterfly=0.5,
        calendar_diagonal=1.0,
        directional_debit_spread=1.0,
        total_risk_mult=0.95,
        short_premium_risk_mult=0.5,
        long_premium_risk_mult=1.0,
        notes=("Uptrend caps short premium, favors directional",),
    ),
    "NORMAL_IV|TRENDING_UP|ELEVATED": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.3,
        calendar_diagonal=0.8,
        directional_debit_spread=0.9,
        total_risk_mult=0.8,
        short_premium_risk_mult=0.3,
        long_premium_risk_mult=0.9,
        notes=("Trend + event — favor directional with reduced size",),
    ),
    "NORMAL_IV|TRENDING_UP|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.7,
        directional_debit_spread=0.8,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.8,
        notes=("Event blocks short premium",),
    ),
    
    "NORMAL_IV|TRENDING_DOWN|NORMAL": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.4,
        calendar_diagonal=0.9,
        directional_debit_spread=1.0,
        total_risk_mult=0.9,
        short_premium_risk_mult=0.4,
        long_premium_risk_mult=1.0,
        notes=("Downtrend heavily caps short premium",),
    ),
    "NORMAL_IV|TRENDING_DOWN|ELEVATED": MatrixEntry(
        iron_condor=0.2,
        broken_wing_butterfly=0.2,
        calendar_diagonal=0.7,
        directional_debit_spread=0.8,
        total_risk_mult=0.75,
        short_premium_risk_mult=0.2,
        long_premium_risk_mult=0.8,
        notes=("Downtrend + event — defensive",),
    ),
    "NORMAL_IV|TRENDING_DOWN|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.6,
        directional_debit_spread=0.7,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.7,
        notes=("Downtrend + event — very defensive",),
    ),
    
    "NORMAL_IV|TRANSITION|NORMAL": MatrixEntry(
        iron_condor=0.4,
        broken_wing_butterfly=0.4,
        calendar_diagonal=0.6,
        directional_debit_spread=0.6,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.5,
        long_premium_risk_mult=0.7,
        notes=("Transition — reduce all exposure",),
    ),
    "NORMAL_IV|TRANSITION|ELEVATED": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.3,
        calendar_diagonal=0.5,
        directional_debit_spread=0.5,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.4,
        long_premium_risk_mult=0.6,
        notes=("Transition + event — conservative",),
    ),
    "NORMAL_IV|TRANSITION|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.4,
        directional_debit_spread=0.4,
        total_risk_mult=0.5,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.5,
        notes=("Transition + event — minimal positions",),
    ),
    
    # ==================== HIGH_IV ====================
    # High IV favors short premium in range-bound, caps long premium
    
    "HIGH_IV|RANGE_BOUND|NORMAL": MatrixEntry(
        iron_condor=1.0,
        broken_wing_butterfly=1.0,
        calendar_diagonal=0.5,
        directional_debit_spread=0.6,
        total_risk_mult=0.95,
        short_premium_risk_mult=1.0,
        long_premium_risk_mult=0.6,
        notes=("HIGH_IV + range — ideal for short premium, cap long (expensive vega)",),
    ),
    "HIGH_IV|RANGE_BOUND|ELEVATED": MatrixEntry(
        iron_condor=0.6,
        broken_wing_butterfly=0.6,
        calendar_diagonal=0.5,
        directional_debit_spread=0.6,
        total_risk_mult=0.85,
        short_premium_risk_mult=0.6,
        long_premium_risk_mult=0.6,
        notes=("HIGH_IV + event approaching — reduce short premium",),
    ),
    "HIGH_IV|RANGE_BOUND|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.5,
        directional_debit_spread=0.6,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.6,
        notes=("Event blocks short premium despite HIGH_IV",),
    ),
    
    "HIGH_IV|TRENDING_UP|NORMAL": MatrixEntry(
        iron_condor=0.4,
        broken_wing_butterfly=0.5,
        calendar_diagonal=0.5,
        directional_debit_spread=1.0,
        total_risk_mult=0.9,
        short_premium_risk_mult=0.5,
        long_premium_risk_mult=0.7,
        notes=("HIGH_IV + uptrend — favor directional, cap neutral",),
    ),
    "HIGH_IV|TRENDING_UP|ELEVATED": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.3,
        calendar_diagonal=0.4,
        directional_debit_spread=0.8,
        total_risk_mult=0.8,
        short_premium_risk_mult=0.3,
        long_premium_risk_mult=0.6,
        notes=("Trend + event — directional preferred",),
    ),
    "HIGH_IV|TRENDING_UP|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.4,
        directional_debit_spread=0.8,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.6,
        notes=("Event blocks short premium",),
    ),
    
    "HIGH_IV|TRENDING_DOWN|NORMAL": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.4,
        calendar_diagonal=0.5,
        directional_debit_spread=1.0,
        total_risk_mult=0.85,
        short_premium_risk_mult=0.4,
        long_premium_risk_mult=0.7,
        notes=("HIGH_IV + downtrend — defensive, favor bearish debit",),
    ),
    "HIGH_IV|TRENDING_DOWN|ELEVATED": MatrixEntry(
        iron_condor=0.2,
        broken_wing_butterfly=0.2,
        calendar_diagonal=0.4,
        directional_debit_spread=0.8,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.2,
        long_premium_risk_mult=0.6,
        notes=("Downtrend + event — very defensive",),
    ),
    "HIGH_IV|TRENDING_DOWN|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.4,
        directional_debit_spread=0.7,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.6,
        notes=("Downtrend + event — minimal exposure",),
    ),
    
    "HIGH_IV|TRANSITION|NORMAL": MatrixEntry(
        iron_condor=0.4,
        broken_wing_butterfly=0.4,
        calendar_diagonal=0.5,
        directional_debit_spread=0.5,
        total_risk_mult=0.7,
        short_premium_risk_mult=0.5,
        long_premium_risk_mult=0.6,
        notes=("HIGH_IV + transition — reduce exposure",),
    ),
    "HIGH_IV|TRANSITION|ELEVATED": MatrixEntry(
        iron_condor=0.3,
        broken_wing_butterfly=0.3,
        calendar_diagonal=0.4,
        directional_debit_spread=0.4,
        total_risk_mult=0.6,
        short_premium_risk_mult=0.4,
        long_premium_risk_mult=0.5,
        notes=("Transition + event — conservative",),
    ),
    "HIGH_IV|TRANSITION|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.4,
        directional_debit_spread=0.4,
        total_risk_mult=0.5,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.5,
        notes=("Transition + event — minimal positions",),
    ),
    
    # ==================== STRESSED_IV ====================
    # Stressed IV = defensive across the board
    
    "STRESSED_IV|RANGE_BOUND|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.3,
        directional_debit_spread=0.3,
        total_risk_mult=0.5,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.4,
        notes=("STRESSED_IV — defensive posture, minimal new positions",),
    ),
    "STRESSED_IV|RANGE_BOUND|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.2,
        total_risk_mult=0.4,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("STRESSED_IV + event — stand aside",),
    ),
    "STRESSED_IV|RANGE_BOUND|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.2,
        total_risk_mult=0.3,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("STRESSED_IV + event — minimal activity",),
    ),
    
    "STRESSED_IV|TRENDING_UP|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.3,
        directional_debit_spread=0.4,
        total_risk_mult=0.5,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.4,
        notes=("STRESSED_IV — small directional positions only",),
    ),
    "STRESSED_IV|TRENDING_UP|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.3,
        total_risk_mult=0.4,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("STRESSED_IV + event — very defensive",),
    ),
    "STRESSED_IV|TRENDING_UP|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.3,
        total_risk_mult=0.3,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("Stand aside — extreme conditions",),
    ),
    
    "STRESSED_IV|TRENDING_DOWN|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.4,
        total_risk_mult=0.4,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.4,
        notes=("STRESSED_IV + downtrend — protective puts only",),
    ),
    "STRESSED_IV|TRENDING_DOWN|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.3,
        total_risk_mult=0.3,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("Crisis conditions — minimal activity",),
    ),
    "STRESSED_IV|TRENDING_DOWN|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.1,
        directional_debit_spread=0.2,
        total_risk_mult=0.25,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.25,
        notes=("Maximum defensive posture",),
    ),
    
    "STRESSED_IV|TRANSITION|NORMAL": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.2,
        directional_debit_spread=0.2,
        total_risk_mult=0.4,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.3,
        notes=("STRESSED_IV + transition — wait for clarity",),
    ),
    "STRESSED_IV|TRANSITION|ELEVATED": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.1,
        directional_debit_spread=0.1,
        total_risk_mult=0.3,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.2,
        notes=("Stand aside",),
    ),
    "STRESSED_IV|TRANSITION|AVOID_SHORT_PREMIUM": MatrixEntry(
        iron_condor=0.0,
        broken_wing_butterfly=0.0,
        calendar_diagonal=0.1,
        directional_debit_spread=0.1,
        total_risk_mult=0.2,
        short_premium_risk_mult=0.0,
        long_premium_risk_mult=0.2,
        notes=("Maximum defensive — stand aside",),
    ),
}


@dataclass(frozen=True)
class PermissionConfig:
    """
    Complete configuration for the Strategy Permissioning Engine.
    
    This is the single source of truth for all caps and thresholds.
    """
    
    strategy_defaults: StrategyDefaultCaps = StrategyDefaultCaps()
    portfolio_defaults: PortfolioDefaultCaps = PortfolioDefaultCaps()
    regime_multipliers: RegimeMultipliers = RegimeMultipliers()
    confidence_gate: ConfidenceGateConfig = ConfidenceGateConfig()
    
    # Minimum multiplier to consider a strategy "allowed"
    # Below this, the strategy is blocked
    min_allowed_multiplier: float = 0.1


# Default configuration instance
DEFAULT_CONFIG = PermissionConfig()
