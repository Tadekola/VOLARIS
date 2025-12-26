"""
Market Data Provider Interface

Abstract interface that all market data providers must implement.
VOLARIS engines interact ONLY with this interface.
"""

from abc import ABC, abstractmethod
from datetime import date
from typing import Optional, List

from .models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)


class MarketDataProvider(ABC):
    """
    Abstract interface for market data providers.
    
    All providers must implement these methods to supply
    standardized snapshots to VOLARIS decision engines.
    """
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name for logging/identification."""
        pass
    
    @property
    @abstractmethod
    def is_available(self) -> bool:
        """Whether this provider is currently available."""
        pass
    
    @abstractmethod
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """
        Get current price snapshot for a symbol.
        
        Args:
            symbol: Underlying symbol (e.g., 'SPY')
        
        Returns:
            PriceSnapshot or None if unavailable
        """
        pass
    
    @abstractmethod
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """
        Get volatility snapshot for a symbol.
        
        Args:
            symbol: Underlying symbol
        
        Returns:
            VolatilitySnapshot or None if unavailable
        """
        pass
    
    @abstractmethod
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """
        Get option chain for a symbol and expiration.
        
        Args:
            symbol: Underlying symbol
            expiration: Expiration date
        
        Returns:
            OptionChainSnapshot or None if unavailable
        """
        pass
    
    @abstractmethod
    def get_expirations(self, symbol: str) -> List[date]:
        """
        Get available expiration dates for a symbol.
        
        Args:
            symbol: Underlying symbol
        
        Returns:
            List of available expiration dates
        """
        pass
    
    @abstractmethod
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """
        Get current event risk snapshot.
        
        Returns:
            EventSnapshot or None if unavailable
        """
        pass
    
    def health_check(self) -> dict:
        """
        Check provider health and return status.
        
        Returns:
            Dict with 'healthy' bool and optional 'message'
        """
        return {
            "provider": self.name,
            "healthy": self.is_available,
            "message": "OK" if self.is_available else "Unavailable",
        }
