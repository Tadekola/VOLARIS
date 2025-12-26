"""
Event Risk Evaluator

Evaluates upcoming macro events to determine whether short premium
strategies should be reduced or avoided entirely.
"""

from dataclasses import dataclass
from datetime import date

from .config import RegimeConfig, DEFAULT_CONFIG
from .inputs import EventCalendar, MacroEventType
from .models import EventRisk


# High-impact events that warrant AVOID_SHORT_PREMIUM
CRITICAL_EVENTS = frozenset({
    MacroEventType.FOMC,
    MacroEventType.CPI,
    MacroEventType.NFP,
})

# Medium-impact events that warrant ELEVATED risk
NOTABLE_EVENTS = frozenset({
    MacroEventType.PPI,
    MacroEventType.GDP,
    MacroEventType.PCE,
    MacroEventType.RETAIL_SALES,
})


@dataclass(frozen=True)
class EventRiskClassification:
    """
    Result of event risk evaluation.
    
    Includes the risk level, confidence, risk multiplier, reasoning, and diagnostics.
    """
    
    risk_level: EventRisk
    confidence: float
    risk_multiplier: float
    reasoning: str
    upcoming_events: tuple[str, ...]
    diagnostics: dict[str, any]


def evaluate_event_risk(
    event_calendar: EventCalendar,
    as_of_date: date,
    config: RegimeConfig = DEFAULT_CONFIG,
) -> EventRiskClassification:
    """
    Evaluate event risk based on upcoming macro events.
    
    Decision Logic:
    1. Check for critical events (FOMC, CPI, NFP) within avoid window
       → AVOID_SHORT_PREMIUM
    2. Check for any high-impact events within elevated window
       → ELEVATED
    3. Check for notable events within elevated window
       → ELEVATED (lower confidence)
    4. Default to NORMAL
    
    Args:
        event_calendar: Calendar of upcoming macro events
        as_of_date: Current date for evaluation
        config: Threshold configuration
        
    Returns:
        EventRiskClassification with risk level and reasoning
    """
    thresholds = config.event_risk
    
    # Get events in relevant windows
    avoid_window_events = event_calendar.high_impact_events_within_days(
        as_of_date, thresholds.avoid_premium_days
    )
    elevated_window_events = event_calendar.high_impact_events_within_days(
        as_of_date, thresholds.elevated_risk_days
    )
    all_events_in_window = event_calendar.events_within_days(
        as_of_date, thresholds.elevated_risk_days
    )
    
    reasons = []
    upcoming = []
    
    # Check for critical events in avoid window
    critical_in_avoid_window = [
        e for e in avoid_window_events 
        if e.event_type in CRITICAL_EVENTS
    ]
    
    if critical_in_avoid_window:
        risk_level = EventRisk.AVOID_SHORT_PREMIUM
        risk_mult = thresholds.risk_mult_avoid
        
        for event in critical_in_avoid_window:
            days_until = (event.event_date - as_of_date).days
            event_str = f"{event.event_type.value.upper()} in {days_until} day(s)"
            upcoming.append(event_str)
            reasons.append(event_str)
        
        reasons.append(f"Critical event within {thresholds.avoid_premium_days}-day window")
        confidence = 0.95
        
    # Check for high-impact events in elevated window
    elif elevated_window_events:
        # Check if any are critical (but outside avoid window)
        critical_in_elevated = [
            e for e in elevated_window_events
            if e.event_type in CRITICAL_EVENTS
        ]
        
        if critical_in_elevated:
            risk_level = EventRisk.ELEVATED
            risk_mult = thresholds.risk_mult_elevated
            
            for event in critical_in_elevated:
                days_until = (event.event_date - as_of_date).days
                event_str = f"{event.event_type.value.upper()} in {days_until} day(s)"
                upcoming.append(event_str)
                reasons.append(event_str)
            
            reasons.append("Critical event approaching — reduce short premium")
            confidence = 0.90
        else:
            # Non-critical but high-impact
            risk_level = EventRisk.ELEVATED
            risk_mult = thresholds.risk_mult_elevated
            
            for event in elevated_window_events:
                days_until = (event.event_date - as_of_date).days
                event_str = f"{event.event_type.value.upper()} in {days_until} day(s)"
                upcoming.append(event_str)
            
            reasons.append(f"{len(elevated_window_events)} high-impact event(s) within {thresholds.elevated_risk_days} days")
            confidence = 0.85
            
    # Check for notable events
    elif all_events_in_window:
        notable_events = [
            e for e in all_events_in_window
            if e.event_type in NOTABLE_EVENTS
        ]
        
        if notable_events:
            risk_level = EventRisk.ELEVATED
            risk_mult = thresholds.risk_mult_elevated
            
            for event in notable_events:
                days_until = (event.event_date - as_of_date).days
                event_str = f"{event.event_type.value.upper()} in {days_until} day(s)"
                upcoming.append(event_str)
            
            reasons.append(f"{len(notable_events)} notable event(s) within {thresholds.elevated_risk_days} days")
            confidence = 0.75
        else:
            # Minor events only
            risk_level = EventRisk.NORMAL
            risk_mult = thresholds.risk_mult_normal
            reasons.append("Only minor events in window")
            confidence = 0.90
    else:
        # No events
        risk_level = EventRisk.NORMAL
        risk_mult = thresholds.risk_mult_normal
        reasons.append(f"No macro events within {thresholds.elevated_risk_days} days")
        confidence = 0.95
    
    # Build diagnostics dict
    diagnostics = {
        "as_of_date": as_of_date.isoformat(),
        "avoid_window_days": thresholds.avoid_premium_days,
        "elevated_window_days": thresholds.elevated_risk_days,
        "critical_events_in_avoid_window": len(critical_in_avoid_window) if 'critical_in_avoid_window' in dir() else 0,
        "high_impact_events_in_elevated_window": len(elevated_window_events),
        "total_events_in_window": len(all_events_in_window),
        "upcoming_events_list": list(upcoming),
    }
    
    return EventRiskClassification(
        risk_level=risk_level,
        confidence=confidence,
        risk_multiplier=risk_mult,
        reasoning="; ".join(reasons),
        upcoming_events=tuple(upcoming),
        diagnostics=diagnostics,
    )
