"""
Public.com Market Data Provider (READ-ONLY)

Provides supplementary market data from Public.com API.
Used primarily for cross-validation of spot prices.

All credentials are read from environment variables:
- PUBLIC_ACCESS_TOKEN: Bearer token for API authentication

SECURITY:
- Never log API keys or tokens
- Never print secrets in error messages
- Gracefully handle missing credentials
- Never execute trades or place orders

NOTE: Public.com is NEVER required to supply option chains.
"""

import os
import logging
from datetime import date, datetime
from typing import Optional, List, Dict, Any

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

from ..models import (
    PriceSnapshot,
    VolatilitySnapshot,
    OptionChainSnapshot,
    EventSnapshot,
)
from ..provider import MarketDataProvider
from ..cache import MarketDataCache


logger = logging.getLogger(__name__)


class PublicProvider(MarketDataProvider):
    """
    Public.com API provider (READ-ONLY).
    
    Provides supplementary market data:
    - Real-time quotes (spot price, bid/ask)
    
    Does NOT provide:
    - Option chains
    - Greeks
    - Volatility data
    
    All credentials from environment variables.
    Fails gracefully if credentials missing or API errors.
    """
    
    BASE_URL = "https://api.public.com/v1"
    
    def __init__(
        self,
        cache: Optional[MarketDataCache] = None,
    ):
        self._cache = cache
        
        # Read credentials from environment (NEVER log the actual values)
        self._access_token = os.environ.get("PUBLIC_ACCESS_TOKEN")
        
        # Check availability
        self._available = self._check_availability()
        self._last_error: Optional[str] = None
    
    def _check_availability(self) -> bool:
        """Check if provider can be used."""
        if not REQUESTS_AVAILABLE:
            logger.warning("requests library not installed - Public provider unavailable")
            return False
        
        if not self._access_token:
            logger.warning("PUBLIC_ACCESS_TOKEN not set - Public provider unavailable")
            return False
        
        return True
    
    @property
    def name(self) -> str:
        return "public"
    
    @property
    def is_available(self) -> bool:
        return self._available
    
    def _get_headers(self) -> Dict[str, str]:
        """Get API request headers (never logs credentials)."""
        if not self._access_token:
            return {}
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
    
    def _make_request(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Make API request to Public.com.
        
        Returns None on any error (network, auth, parse).
        Never raises exceptions to callers.
        Never logs response bodies that might contain auth info.
        """
        if not self._available:
            return None
        
        try:
            url = f"{self.BASE_URL}{endpoint}"
            response = requests.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=10,
            )
            
            # Check for auth errors without logging details
            if response.status_code == 401:
                self._last_error = "Authentication failed"
                logger.warning("Public.com API authentication failed")
                return None
            
            if response.status_code == 403:
                self._last_error = "Access forbidden"
                logger.warning("Public.com API access forbidden")
                return None
            
            if response.status_code == 429:
                self._last_error = "Rate limit exceeded"
                logger.warning("Public.com API rate limit exceeded")
                return None
            
            if not response.ok:
                self._last_error = f"HTTP {response.status_code}"
                logger.warning(f"Public.com API error: HTTP {response.status_code}")
                return None
            
            return response.json()
            
        except requests.exceptions.Timeout:
            self._last_error = "Request timeout"
            logger.warning("Public.com API request timeout")
            return None
        except requests.exceptions.ConnectionError:
            self._last_error = "Connection error"
            logger.warning("Public.com API connection error")
            return None
        except requests.exceptions.RequestException:
            # Sanitize error message to avoid leaking credentials
            self._last_error = "Request failed"
            logger.warning("Public.com API request failed")
            return None
        except ValueError:
            self._last_error = "Invalid JSON response"
            logger.warning("Public.com API returned invalid JSON")
            return None
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """Get price snapshot from Public.com quotes endpoint."""
        if not self._available:
            return None
        
        # Check cache
        if self._cache:
            cached = self._cache.get("price", f"public_{symbol}")
            if cached:
                return cached
        
        # Fetch quote
        data = self._make_request(f"/market/quotes/{symbol}")
        if not data:
            return None
        
        try:
            # Parse Public.com response format
            quote = data.get("quote") or data
            
            if not quote:
                return None
            
            # Extract price - Public.com may use different field names
            price = (
                quote.get("last_price") or
                quote.get("lastPrice") or
                quote.get("price") or
                quote.get("last") or
                0.0
            )
            
            if not price or price <= 0:
                return None
            
            snapshot = PriceSnapshot(
                symbol=symbol,
                spot_price=float(price),
                timestamp=datetime.now(),
                prev_close=float(quote.get("previous_close") or quote.get("prevClose") or 0) or None,
                day_high=float(quote.get("high") or quote.get("dayHigh") or 0) or None,
                day_low=float(quote.get("low") or quote.get("dayLow") or 0) or None,
                historical_ohlc=(),
            )
            
            # Cache result
            if self._cache:
                self._cache.set("price", f"public_{symbol}", snapshot)
            
            return snapshot
            
        except (KeyError, TypeError, ValueError) as e:
            logger.warning(f"Failed to parse Public.com quote for {symbol}")
            return None
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """
        Get volatility snapshot.
        
        Public.com does not provide volatility data.
        Returns None - use Tradier or Yahoo for volatility.
        """
        return None
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """
        Get option chain.
        
        Public.com does not provide option chain data.
        Returns None - use Tradier for option chains.
        """
        return None
    
    def get_expirations(self, symbol: str) -> List[date]:
        """
        Get available expirations.
        
        Public.com does not provide options data.
        Returns empty list.
        """
        return []
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """
        Get event snapshot.
        
        Public.com does not provide economic calendar data.
        Returns None.
        """
        return None
    
    def health_check(self) -> dict:
        """Check Public.com API health."""
        result = {
            "provider": self.name,
            "healthy": self._available,
            "has_access_token": self._access_token is not None,
            "last_error": self._last_error,
            "capabilities": ["quotes"],  # Only provides quotes
        }
        
        if not self._available:
            result["message"] = "Credentials not configured"
        elif self._last_error:
            result["message"] = self._last_error
        else:
            result["message"] = "OK"
        
        return result
