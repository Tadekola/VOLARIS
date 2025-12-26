"""
Trade Management Engine

Main entry point for evaluating positions and recommending management actions.
"""

import sys
import os
from typing import Optional

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from regime.models import RegimeState, EventRisk
from volaris.permissions import PermissionState, StrategyType

from .models import (
    ManagementAction,
    Urgency,
    TradeManagementDecision,
    PositionMetrics,
)
from .config import ManagementConfig, DEFAULT_MANAGEMENT_CONFIG


def _get_strategy_type_enum(strategy_type_str: str) -> Optional[StrategyType]:
    """Convert strategy type string to enum."""
    mapping = {
        "iron_condor": StrategyType.IRON_CONDOR,
        "broken_wing_butterfly": StrategyType.BROKEN_WING_BUTTERFLY,
        "calendar_diagonal": StrategyType.CALENDAR_DIAGONAL,
        "directional_debit_spread": StrategyType.DIRECTIONAL_DEBIT_SPREAD,
    }
    return mapping.get(strategy_type_str)


def _determine_urgency(
    action: ManagementAction,
    metrics: PositionMetrics,
    config: ManagementConfig,
) -> Urgency:
    """Determine urgency level based on action and metrics."""
    # Force exit is always HIGH
    if action == ManagementAction.FORCE_EXIT:
        return Urgency.HIGH
    
    # Cut loss is HIGH if loss is severe
    if action == ManagementAction.CUT_LOSS:
        if metrics.loss_pct > 0.75:
            return Urgency.HIGH
        return Urgency.MEDIUM
    
    # Time-based urgency
    if metrics.current_dte <= config.high_urgency_dte:
        return Urgency.HIGH
    elif metrics.current_dte <= config.medium_urgency_dte:
        return Urgency.MEDIUM
    
    # Take profit is MEDIUM urgency
    if action == ManagementAction.TAKE_PROFIT:
        return Urgency.MEDIUM
    
    return Urgency.LOW


def _check_force_exit(
    metrics: PositionMetrics,
    regime_state: Optional[RegimeState],
    config: ManagementConfig,
) -> Optional[tuple[ManagementAction, list[str], list[str]]]:
    """Check if force exit is required."""
    reason_codes = []
    notes = []
    
    # Check event risk for short premium strategies
    if regime_state and config.loss_limits.force_exit_on_avoid_premium:
        if (
            regime_state.event_risk == EventRisk.AVOID_SHORT_PREMIUM
            and metrics.is_short_premium
        ):
            reason_codes.append("event_risk_avoid_premium")
            notes.append(
                f"Event risk escalated to AVOID_SHORT_PREMIUM - "
                f"force exit required for short premium strategy"
            )
            return (ManagementAction.FORCE_EXIT, reason_codes, notes)
    
    return None


def _check_cut_loss(
    metrics: PositionMetrics,
    config: ManagementConfig,
) -> Optional[tuple[ManagementAction, list[str], list[str]]]:
    """Check if loss limit is breached."""
    reason_codes = []
    notes = []
    
    if metrics.loss_pct >= config.loss_limits.max_loss_exit_pct:
        reason_codes.append("max_loss_exceeded")
        notes.append(
            f"Loss at {metrics.loss_pct:.1%} of max loss "
            f"(threshold: {config.loss_limits.max_loss_exit_pct:.0%})"
        )
        return (ManagementAction.CUT_LOSS, reason_codes, notes)
    
    return None


def _check_take_profit(
    metrics: PositionMetrics,
    config: ManagementConfig,
) -> Optional[tuple[ManagementAction, list[str], list[str]]]:
    """Check if profit target is reached."""
    reason_codes = []
    notes = []
    
    if metrics.strategy_type in ("iron_condor", "broken_wing_butterfly"):
        # Credit strategies
        target = config.profit_targets.credit_strategy_profit_target_pct
        if metrics.profit_pct >= target:
            reason_codes.append("profit_target_reached")
            notes.append(
                f"Profit at {metrics.profit_pct:.1%} of max profit "
                f"(target: {target:.0%})"
            )
            return (ManagementAction.TAKE_PROFIT, reason_codes, notes)
    
    elif metrics.strategy_type == "directional_debit_spread":
        # Debit strategies
        target = config.profit_targets.debit_strategy_profit_target_pct
        if metrics.profit_pct >= target:
            reason_codes.append("profit_target_reached")
            notes.append(
                f"Profit at {metrics.profit_pct:.1%} of max profit "
                f"(target: {target:.0%})"
            )
            return (ManagementAction.TAKE_PROFIT, reason_codes, notes)
    
    elif metrics.strategy_type == "calendar_diagonal":
        # Calendar/Diagonal - check mark vs entry
        if metrics.entry_credit_or_debit > 0:  # Debit
            target_mark = metrics.entry_credit_or_debit * config.profit_targets.calendar_profit_multiplier
            if metrics.current_mark >= target_mark:
                reason_codes.append("calendar_profit_target")
                notes.append(
                    f"Mark ${metrics.current_mark:.2f} >= target ${target_mark:.2f}"
                )
                return (ManagementAction.TAKE_PROFIT, reason_codes, notes)
    
    return None


def _check_time_exit(
    metrics: PositionMetrics,
    config: ManagementConfig,
    permission_state: Optional[PermissionState],
) -> Optional[tuple[ManagementAction, list[str], list[str]]]:
    """Check if time-based exit or roll is needed."""
    reason_codes = []
    notes = []
    
    if metrics.strategy_type in ("iron_condor", "broken_wing_butterfly"):
        # Credit strategies
        if metrics.current_dte <= config.dte_thresholds.credit_strategy_min_dte:
            # Check roll eligibility
            roll_eligible = _check_roll_eligibility(metrics, permission_state, config)
            
            if roll_eligible:
                reason_codes.append("dte_below_minimum")
                reason_codes.append("roll_eligible")
                notes.append(
                    f"DTE {metrics.current_dte} <= minimum "
                    f"{config.dte_thresholds.credit_strategy_min_dte}"
                )
                notes.append("Roll eligible - consider rolling to next expiration")
                return (ManagementAction.ROLL, reason_codes, notes)
            else:
                reason_codes.append("dte_below_minimum")
                notes.append(
                    f"DTE {metrics.current_dte} <= minimum "
                    f"{config.dte_thresholds.credit_strategy_min_dte}"
                )
                notes.append("Roll not eligible - exit position")
                return (ManagementAction.EXIT_TIME, reason_codes, notes)
    
    elif metrics.strategy_type == "directional_debit_spread":
        # Debit strategies
        if metrics.current_dte <= config.dte_thresholds.debit_strategy_min_dte:
            if metrics.unrealized_pnl <= 0:
                reason_codes.append("dte_below_minimum")
                reason_codes.append("thesis_invalidated")
                notes.append(
                    f"DTE {metrics.current_dte} <= minimum "
                    f"{config.dte_thresholds.debit_strategy_min_dte}"
                )
                notes.append("Not profitable - exit to avoid further decay")
                return (ManagementAction.EXIT_TIME, reason_codes, notes)
    
    elif metrics.strategy_type == "calendar_diagonal":
        # Calendar/Diagonal - check front leg
        front_dte = metrics.front_leg_dte or metrics.current_dte
        if front_dte <= config.dte_thresholds.calendar_front_leg_min_dte:
            reason_codes.append("front_leg_expiring")
            notes.append(
                f"Front leg DTE {front_dte} <= minimum "
                f"{config.dte_thresholds.calendar_front_leg_min_dte}"
            )
            
            if metrics.unrealized_pnl > 0:
                notes.append("Close profitable position before front expiration")
                return (ManagementAction.TAKE_PROFIT, reason_codes, notes)
            else:
                notes.append("Close position before front expiration")
                return (ManagementAction.EXIT_TIME, reason_codes, notes)
    
    return None


def _check_roll_eligibility(
    metrics: PositionMetrics,
    permission_state: Optional[PermissionState],
    config: ManagementConfig,
) -> bool:
    """Check if position is eligible for rolling."""
    roll_config = config.roll_eligibility
    
    # Check if regime still allows strategy
    if roll_config.require_regime_allows and permission_state:
        strategy_enum = _get_strategy_type_enum(metrics.strategy_type)
        if strategy_enum and not permission_state.is_allowed(strategy_enum):
            return False
    
    # For MVP, we assume roll is eligible if strategy is still allowed
    # Full implementation would check credit improvement and risk reduction
    return True


def _check_adjustment_needed(
    metrics: PositionMetrics,
    config: ManagementConfig,
) -> Optional[tuple[ManagementAction, list[str], list[str]]]:
    """Check if position adjustment is warranted."""
    reason_codes = []
    notes = []
    
    # Check for approaching loss warning threshold
    if (
        metrics.loss_pct >= config.loss_limits.warning_loss_pct
        and metrics.loss_pct < config.loss_limits.max_loss_exit_pct
    ):
        # Position is stressed but not at exit level
        if metrics.current_dte > config.dte_thresholds.credit_strategy_min_dte:
            reason_codes.append("loss_warning")
            notes.append(
                f"Loss at {metrics.loss_pct:.1%} - approaching exit threshold"
            )
            notes.append("Consider adjustment to reduce risk")
            return (ManagementAction.ADJUST, reason_codes, notes)
    
    return None


def _generate_hold_decision(
    metrics: PositionMetrics,
    config: ManagementConfig,
) -> tuple[list[str], list[str]]:
    """Generate notes for a HOLD decision."""
    reason_codes = ["within_parameters"]
    notes = []
    
    if metrics.unrealized_pnl > 0:
        notes.append(f"Profitable at {metrics.profit_pct:.1%} of max profit")
    else:
        notes.append(f"Loss at {metrics.loss_pct:.1%} of max loss (within limits)")
    
    notes.append(f"DTE: {metrics.current_dte} days remaining")
    
    # Add status notes
    if metrics.strategy_type in ("iron_condor", "broken_wing_butterfly"):
        target = config.profit_targets.credit_strategy_profit_target_pct
        if metrics.profit_pct > 0:
            notes.append(f"Progress to profit target: {metrics.profit_pct / target:.0%}")
    
    return (reason_codes, notes)


def evaluate_position(
    metrics: PositionMetrics,
    regime_state: Optional[RegimeState] = None,
    permission_state: Optional[PermissionState] = None,
    config: ManagementConfig = DEFAULT_MANAGEMENT_CONFIG,
) -> TradeManagementDecision:
    """
    Evaluate a position and recommend a management action.
    
    Args:
        metrics: Current position metrics
        regime_state: Current regime state (optional, for event risk)
        permission_state: Current permission state (optional, for roll eligibility)
        config: Management configuration
    
    Returns:
        TradeManagementDecision with recommended action
    """
    triggered_rules = []
    
    # Priority 1: Force exit (event risk)
    result = _check_force_exit(metrics, regime_state, config)
    if result:
        action, reason_codes, notes = result
        triggered_rules.append("force_exit_event_risk")
        return TradeManagementDecision(
            position_id=metrics.position_id,
            strategy_type=metrics.strategy_type,
            underlying=metrics.underlying,
            action=action,
            urgency=_determine_urgency(action, metrics, config),
            reason_codes=tuple(reason_codes),
            notes=tuple(notes),
            triggered_rules=tuple(triggered_rules),
            metrics_snapshot=metrics.to_dict(),
        )
    
    # Priority 2: Cut loss
    result = _check_cut_loss(metrics, config)
    if result:
        action, reason_codes, notes = result
        triggered_rules.append("loss_limit_rule")
        return TradeManagementDecision(
            position_id=metrics.position_id,
            strategy_type=metrics.strategy_type,
            underlying=metrics.underlying,
            action=action,
            urgency=_determine_urgency(action, metrics, config),
            reason_codes=tuple(reason_codes),
            notes=tuple(notes),
            triggered_rules=tuple(triggered_rules),
            metrics_snapshot=metrics.to_dict(),
        )
    
    # Priority 3: Take profit
    result = _check_take_profit(metrics, config)
    if result:
        action, reason_codes, notes = result
        triggered_rules.append("profit_target_rule")
        return TradeManagementDecision(
            position_id=metrics.position_id,
            strategy_type=metrics.strategy_type,
            underlying=metrics.underlying,
            action=action,
            urgency=_determine_urgency(action, metrics, config),
            reason_codes=tuple(reason_codes),
            notes=tuple(notes),
            triggered_rules=tuple(triggered_rules),
            metrics_snapshot=metrics.to_dict(),
        )
    
    # Priority 4: Time exit / roll
    result = _check_time_exit(metrics, config, permission_state)
    if result:
        action, reason_codes, notes = result
        triggered_rules.append("dte_threshold_rule")
        return TradeManagementDecision(
            position_id=metrics.position_id,
            strategy_type=metrics.strategy_type,
            underlying=metrics.underlying,
            action=action,
            urgency=_determine_urgency(action, metrics, config),
            reason_codes=tuple(reason_codes),
            notes=tuple(notes),
            triggered_rules=tuple(triggered_rules),
            metrics_snapshot=metrics.to_dict(),
        )
    
    # Priority 5: Adjustment check
    result = _check_adjustment_needed(metrics, config)
    if result:
        action, reason_codes, notes = result
        triggered_rules.append("adjustment_rule")
        return TradeManagementDecision(
            position_id=metrics.position_id,
            strategy_type=metrics.strategy_type,
            underlying=metrics.underlying,
            action=action,
            urgency=_determine_urgency(action, metrics, config),
            reason_codes=tuple(reason_codes),
            notes=tuple(notes),
            triggered_rules=tuple(triggered_rules),
            metrics_snapshot=metrics.to_dict(),
        )
    
    # Default: HOLD
    reason_codes, notes = _generate_hold_decision(metrics, config)
    triggered_rules.append("hold_default")
    
    return TradeManagementDecision(
        position_id=metrics.position_id,
        strategy_type=metrics.strategy_type,
        underlying=metrics.underlying,
        action=ManagementAction.HOLD,
        urgency=Urgency.LOW,
        reason_codes=tuple(reason_codes),
        notes=tuple(notes),
        triggered_rules=tuple(triggered_rules),
        metrics_snapshot=metrics.to_dict(),
    )


def evaluate_positions(
    positions: list[PositionMetrics],
    regime_state: Optional[RegimeState] = None,
    permission_state: Optional[PermissionState] = None,
    config: ManagementConfig = DEFAULT_MANAGEMENT_CONFIG,
) -> list[TradeManagementDecision]:
    """
    Evaluate multiple positions.
    
    Returns list of decisions sorted by urgency (HIGH first).
    """
    decisions = [
        evaluate_position(metrics, regime_state, permission_state, config)
        for metrics in positions
    ]
    
    # Sort by urgency (HIGH=0, MEDIUM=1, LOW=2)
    urgency_order = {Urgency.HIGH: 0, Urgency.MEDIUM: 1, Urgency.LOW: 2}
    decisions.sort(key=lambda d: urgency_order[d.urgency])
    
    return decisions
