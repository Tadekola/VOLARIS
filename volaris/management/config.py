"""
Configuration for Trade Management Engine

All profit targets, loss limits, and DTE thresholds are defined here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProfitTargetConfig:
    """Profit-taking thresholds by strategy type."""
    
    # Credit strategies (IC, BWB)
    credit_strategy_profit_target_pct: float = 0.50
    """Take profit at 50% of max profit for credit strategies."""
    
    credit_strategy_aggressive_target_pct: float = 0.70
    """Aggressive profit target at 70%."""
    
    # Debit strategies (directional spreads)
    debit_strategy_profit_target_pct: float = 0.80
    """Take profit at 80% of max profit for debit strategies."""
    
    debit_strategy_full_target_pct: float = 1.00
    """Full profit target at 100%."""
    
    # Calendar/Diagonal
    calendar_profit_multiplier: float = 1.25
    """Take profit when mark > entry * this multiplier."""


@dataclass(frozen=True)
class LossLimitConfig:
    """Loss control thresholds."""
    
    # Standard loss limits
    max_loss_exit_pct: float = 0.75
    """Exit if loss reaches 75% of max loss."""
    
    warning_loss_pct: float = 0.50
    """Warning when loss reaches 50% of max loss."""
    
    # Aggressive loss limit (optional tighter control)
    aggressive_loss_exit_pct: float = 0.50
    """Aggressive exit at 50% of max loss."""
    
    # Event-driven
    force_exit_on_avoid_premium: bool = True
    """Force exit short premium when event risk is AVOID_SHORT_PREMIUM."""


@dataclass(frozen=True)
class DTEThresholdConfig:
    """Time-based exit thresholds."""
    
    # Credit strategies
    credit_strategy_min_dte: int = 7
    """Exit or roll credit strategies at this DTE."""
    
    credit_strategy_roll_dte: int = 14
    """Consider rolling at this DTE."""
    
    # Debit strategies
    debit_strategy_min_dte: int = 5
    """Exit debit strategies at this DTE if not profitable."""
    
    # Calendar/Diagonal
    calendar_front_leg_min_dte: int = 5
    """Exit calendars when front leg reaches this DTE."""
    
    calendar_roll_front_dte: int = 10
    """Consider rolling front leg at this DTE."""


@dataclass(frozen=True)
class RollEligibilityConfig:
    """Criteria for roll eligibility."""
    
    require_credit_improvement: bool = True
    """Roll must improve credit received."""
    
    min_credit_improvement_pct: float = 0.10
    """Minimum 10% credit improvement required."""
    
    require_risk_reduction: bool = False
    """Roll must reduce max loss."""
    
    require_regime_allows: bool = True
    """Regime must still allow the strategy."""


@dataclass(frozen=True)
class ManagementConfig:
    """
    Complete configuration for Trade Management Engine.
    
    Single source of truth for all management parameters.
    """
    
    profit_targets: ProfitTargetConfig = ProfitTargetConfig()
    loss_limits: LossLimitConfig = LossLimitConfig()
    dte_thresholds: DTEThresholdConfig = DTEThresholdConfig()
    roll_eligibility: RollEligibilityConfig = RollEligibilityConfig()
    
    # Review frequency
    high_urgency_dte: int = 3
    """DTE threshold for HIGH urgency."""
    
    medium_urgency_dte: int = 7
    """DTE threshold for MEDIUM urgency."""


# Default configuration instance
DEFAULT_MANAGEMENT_CONFIG = ManagementConfig()
