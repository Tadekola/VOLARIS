"""
I/O Helpers for Runner

Load and save JSON/CSV files for the daily runner.
"""

import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import List, Optional, Any

from volaris.portfolio.models import OpenPosition, PositionStatus
from volaris.management.models import PositionMetrics


def ensure_directory(path: Path) -> None:
    """Ensure directory exists."""
    path.mkdir(parents=True, exist_ok=True)


def load_open_positions(file_path: Optional[str]) -> List[OpenPosition]:
    """
    Load open positions from JSON file.
    
    Returns empty list if file doesn't exist or is invalid.
    """
    if not file_path:
        return []
    
    path = Path(file_path)
    if not path.exists():
        return []
    
    try:
        with open(path, 'r') as f:
            data = json.load(f)
        
        positions = []
        for item in data.get("positions", []):
            # Build greeks if available
            greeks = None
            if any(item.get(g) is not None for g in ["delta", "gamma", "theta", "vega"]):
                from volaris.strategies.iron_condor.models import GreeksSnapshot
                greeks = GreeksSnapshot(
                    delta=item.get("delta", 0),
                    gamma=item.get("gamma", 0),
                    theta=item.get("theta", 0),
                    vega=item.get("vega", 0),
                )
            
            position = OpenPosition(
                position_id=item["position_id"],
                strategy_type=item["strategy_type"],
                underlying=item["underlying"],
                expiration=date.fromisoformat(item["expiration"]),
                contracts=item["contracts"],
                entry_date=date.fromisoformat(item["entry_date"]) if item.get("entry_date") else None,
                entry_price=item["entry_price"],
                per_contract_max_loss=item.get("per_contract_max_loss", 0),
                status=PositionStatus(item.get("status", "open")),
                greeks=greeks,
            )
            # Store extra fields for management evaluation
            position._current_price = item.get("current_price")
            position._unrealized_pnl = item.get("unrealized_pnl")
            positions.append(position)
        
        return positions
        
    except (json.JSONDecodeError, KeyError, ValueError) as e:
        print(f"Warning: Failed to load positions from {file_path}: {e}")
        return []


def positions_to_metrics(positions: List[OpenPosition]) -> List[PositionMetrics]:
    """Convert OpenPositions to PositionMetrics for management evaluation."""
    metrics_list = []
    
    for pos in positions:
        # Get extra fields if available (stored by load_open_positions)
        current_price = getattr(pos, '_current_price', None) or pos.entry_price
        unrealized = getattr(pos, '_unrealized_pnl', None) or 0.0
        
        # Get Greeks if available
        delta = pos.greeks.delta if pos.greeks else None
        theta = pos.greeks.theta if pos.greeks else None
        vega = pos.greeks.vega if pos.greeks else None
        
        metrics = PositionMetrics(
            position_id=pos.position_id,
            strategy_type=pos.strategy_type,
            underlying=pos.underlying,
            entry_credit_or_debit=pos.entry_price,
            entry_max_loss=pos.per_contract_max_loss,
            entry_dte=45,  # Default if not tracked
            contracts=pos.contracts,
            current_mark=current_price,
            current_dte=pos.days_to_expiration or 30,
            unrealized_pnl=unrealized,
            current_delta=delta,
            current_vega=vega,
            current_theta=theta,
        )
        metrics_list.append(metrics)
    
    return metrics_list


def save_json(data: Any, file_path: Path) -> None:
    """Save data to JSON file."""
    ensure_directory(file_path.parent)
    
    with open(file_path, 'w') as f:
        json.dump(data, f, indent=2, default=_json_serializer)


def save_csv(rows: List[dict], file_path: Path, fieldnames: Optional[List[str]] = None) -> None:
    """Save rows to CSV file."""
    if not rows:
        return
    
    ensure_directory(file_path.parent)
    
    if fieldnames is None:
        fieldnames = list(rows[0].keys())
    
    with open(file_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def save_text(content: str, file_path: Path) -> None:
    """Save text content to file."""
    ensure_directory(file_path.parent)
    
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)


def _json_serializer(obj):
    """Custom JSON serializer for dates and other types."""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if hasattr(obj, 'to_dict'):
        return obj.to_dict()
    if hasattr(obj, 'value'):  # Enum
        return obj.value
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")
