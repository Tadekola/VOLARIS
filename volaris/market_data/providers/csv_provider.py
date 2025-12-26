"""
CSV Market Data Provider

Reads market data from CSV/JSON files.
Enables manual data snapshots for offline analysis.
"""

import json
import os
from datetime import date, datetime
from pathlib import Path
from typing import Optional, List

from ..models import (
    OHLCBar,
    OptionContract,
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    UpcomingEvent,
    EventSnapshot,
    EventRiskLevel,
    OptionType,
)
from ..provider import MarketDataProvider
from ..cache import MarketDataCache


class CSVProvider(MarketDataProvider):
    """
    CSV/JSON file-based market data provider.
    
    Reads data from local files for offline analysis
    and manual data snapshots.
    
    Expected directory structure:
    data_path/
      prices/
        SPY.json
        QQQ.json
      volatility/
        SPY.json
      chains/
        SPY_2026-02-08.json
      events.json
    """
    
    def __init__(
        self,
        data_path: Optional[str] = None,
        cache: Optional[MarketDataCache] = None,
    ):
        self._data_path = Path(data_path) if data_path else None
        self._cache = cache
        self._available = self._check_available()
    
    def _check_available(self) -> bool:
        """Check if data path exists and is accessible."""
        if self._data_path is None:
            return False
        return self._data_path.exists() and self._data_path.is_dir()
    
    @property
    def name(self) -> str:
        return "csv"
    
    @property
    def is_available(self) -> bool:
        return self._available
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """Load price snapshot from file."""
        if not self._available:
            return None
        
        if self._cache:
            cached = self._cache.get("price", symbol)
            if cached:
                return cached
        
        file_path = self._data_path / "prices" / f"{symbol.upper()}.json"
        if not file_path.exists():
            return None
        
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            # Parse historical OHLC
            historical = []
            for bar_data in data.get("historical_ohlc", []):
                historical.append(OHLCBar(
                    date=date.fromisoformat(bar_data["date"]),
                    open=bar_data["open"],
                    high=bar_data["high"],
                    low=bar_data["low"],
                    close=bar_data["close"],
                    volume=bar_data.get("volume", 0),
                ))
            
            snapshot = PriceSnapshot(
                symbol=data["symbol"],
                spot_price=data["spot_price"],
                timestamp=datetime.fromisoformat(data["timestamp"]),
                historical_ohlc=tuple(historical),
                atr=data.get("atr"),
                prev_close=data.get("prev_close"),
                day_high=data.get("day_high"),
                day_low=data.get("day_low"),
            )
            
            if self._cache:
                self._cache.set("price", snapshot, symbol)
            
            return snapshot
            
        except (json.JSONDecodeError, KeyError, ValueError):
            return None
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """Load volatility snapshot from file."""
        if not self._available:
            return None
        
        if self._cache:
            cached = self._cache.get("volatility", symbol)
            if cached:
                return cached
        
        file_path = self._data_path / "volatility" / f"{symbol.upper()}.json"
        if not file_path.exists():
            return None
        
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            # Parse term structure (keys are strings in JSON)
            term_structure = {
                int(k): v for k, v in data.get("term_structure", {}).items()
            }
            
            snapshot = VolatilitySnapshot(
                symbol=data["symbol"],
                timestamp=datetime.fromisoformat(data["timestamp"]),
                iv_current=data["iv_current"],
                iv_rank=data["iv_rank"],
                iv_percentile=data["iv_percentile"],
                term_structure=term_structure,
                hv_20=data.get("hv_20"),
                hv_50=data.get("hv_50"),
            )
            
            if self._cache:
                self._cache.set("volatility", snapshot, symbol)
            
            return snapshot
            
        except (json.JSONDecodeError, KeyError, ValueError):
            return None
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """Load option chain from file."""
        if not self._available:
            return None
        
        cache_key = f"{symbol}_{expiration.isoformat()}"
        
        if self._cache:
            cached = self._cache.get("chain", cache_key)
            if cached:
                return cached
        
        file_path = self._data_path / "chains" / f"{symbol.upper()}_{expiration.isoformat()}.json"
        if not file_path.exists():
            return None
        
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            calls = [self._parse_option_contract(c) for c in data.get("calls", [])]
            puts = [self._parse_option_contract(p) for p in data.get("puts", [])]
            
            snapshot = OptionChainSnapshot(
                symbol=data["symbol"],
                expiration=date.fromisoformat(data["expiration"]),
                timestamp=datetime.fromisoformat(data["timestamp"]),
                spot_price=data["spot_price"],
                calls=tuple(calls),
                puts=tuple(puts),
            )
            
            if self._cache:
                self._cache.set("chain", snapshot, cache_key)
            
            return snapshot
            
        except (json.JSONDecodeError, KeyError, ValueError):
            return None
    
    def get_expirations(self, symbol: str) -> List[date]:
        """List available expiration files for symbol."""
        if not self._available:
            return []
        
        chains_dir = self._data_path / "chains"
        if not chains_dir.exists():
            return []
        
        expirations = []
        prefix = f"{symbol.upper()}_"
        
        for file_path in chains_dir.glob(f"{prefix}*.json"):
            try:
                date_str = file_path.stem.replace(prefix, "")
                expirations.append(date.fromisoformat(date_str))
            except ValueError:
                continue
        
        return sorted(expirations)
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """Load event snapshot from file."""
        if not self._available:
            return None
        
        if self._cache:
            cached = self._cache.get("event", "global")
            if cached:
                return cached
        
        file_path = self._data_path / "events.json"
        if not file_path.exists():
            return None
        
        try:
            with open(file_path, 'r') as f:
                data = json.load(f)
            
            events = []
            for e in data.get("upcoming_events", []):
                events.append(UpcomingEvent(
                    event_type=e["event_type"],
                    event_date=date.fromisoformat(e["event_date"]),
                    description=e["description"],
                    impact=e.get("impact", "medium"),
                ))
            
            snapshot = EventSnapshot(
                timestamp=datetime.fromisoformat(data["timestamp"]),
                upcoming_events=tuple(events),
                event_risk=EventRiskLevel(data.get("event_risk", "normal")),
                notes=data.get("notes", ""),
            )
            
            if self._cache:
                self._cache.set("event", snapshot, "global")
            
            return snapshot
            
        except (json.JSONDecodeError, KeyError, ValueError):
            return None
    
    def _parse_option_contract(self, data: dict) -> OptionContract:
        """Parse option contract from dict."""
        return OptionContract(
            symbol=data["symbol"],
            underlying=data["underlying"],
            expiration=date.fromisoformat(data["expiration"]),
            strike=data["strike"],
            option_type=OptionType(data["option_type"]),
            bid=data["bid"],
            ask=data["ask"],
            last=data.get("last"),
            volume=data.get("volume", 0),
            open_interest=data.get("open_interest", 0),
            implied_volatility=data.get("implied_volatility", 0.0),
            delta=data.get("delta"),
            gamma=data.get("gamma"),
            theta=data.get("theta"),
            vega=data.get("vega"),
        )
