"""
Tradier Market Data Provider (READ-ONLY)

Provides real-time and historical market data from Tradier API.
All credentials are read from environment variables:
- TRADIER_API_KEY: Bearer token for API authentication
- TRADIER_SANDBOX: If "true", use sandbox environment

SECURITY:
- Never log API keys or tokens
- Never print secrets in error messages
- Gracefully handle missing credentials
- Never execute trades or place orders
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


logger = logging.getLogger(__name__)


class TradierProvider(MarketDataProvider):
    """
    Tradier API provider (READ-ONLY).
    
    Provides market data from Tradier's API:
    - Real-time quotes (spot price, bid/ask)
    - Option chains with Greeks
    - Historical price data
    
    All credentials from environment variables.
    Fails gracefully if credentials missing or API errors.
    """
    
    SANDBOX_URL = "https://sandbox.tradier.com/v1"
    PRODUCTION_URL = "https://api.tradier.com/v1"
    
    def __init__(
        self,
        sandbox: Optional[bool] = None,
        cache: Optional[MarketDataCache] = None,
    ):
        self._cache = cache
        
        # Determine sandbox mode from env or parameter
        if sandbox is None:
            env_sandbox = os.environ.get("TRADIER_SANDBOX", "true").lower()
            self._sandbox = env_sandbox in ("true", "1", "yes")
        else:
            self._sandbox = sandbox
        
        self._base_url = self.SANDBOX_URL if self._sandbox else self.PRODUCTION_URL
        
        # Read credentials from environment (NEVER log the actual values)
        self._api_key = os.environ.get("TRADIER_API_KEY")
        
        # Check availability
        self._available = self._check_availability()
        self._last_error: Optional[str] = None
    
    def _check_availability(self) -> bool:
        """Check if provider can be used."""
        if not REQUESTS_AVAILABLE:
            logger.warning("requests library not installed - Tradier provider unavailable")
            return False
        
        if not self._api_key:
            logger.warning("TRADIER_API_KEY not set - Tradier provider unavailable")
            return False
        
        return True
    
    @property
    def name(self) -> str:
        env = "sandbox" if self._sandbox else "production"
        return f"tradier_{env}"
    
    @property
    def is_available(self) -> bool:
        return self._available
    
    def _get_headers(self) -> Dict[str, str]:
        """Get API request headers (never logs credentials)."""
        if not self._api_key:
            return {}
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
        }
    
    def _make_request(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Make API request to Tradier.
        
        Returns None on any error (network, auth, parse).
        Never raises exceptions to callers.
        Never logs response bodies that might contain auth info.
        """
        if not self._available:
            return None
        
        try:
            url = f"{self._base_url}{endpoint}"
            response = requests.get(
                url,
                headers=self._get_headers(),
                params=params,
                timeout=10,
            )
            
            # Check for auth errors without logging details
            if response.status_code == 401:
                self._last_error = "Authentication failed"
                logger.warning("Tradier API authentication failed")
                return None
            
            if response.status_code == 403:
                self._last_error = "Access forbidden"
                logger.warning("Tradier API access forbidden")
                return None
            
            if response.status_code == 429:
                self._last_error = "Rate limit exceeded"
                logger.warning("Tradier API rate limit exceeded")
                return None
            
            if not response.ok:
                self._last_error = f"HTTP {response.status_code}"
                logger.warning(f"Tradier API error: HTTP {response.status_code}")
                return None
            
            return response.json()
            
        except requests.exceptions.Timeout:
            self._last_error = "Request timeout"
            logger.warning("Tradier API request timeout")
            return None
        except requests.exceptions.ConnectionError:
            self._last_error = "Connection error"
            logger.warning("Tradier API connection error")
            return None
        except requests.exceptions.RequestException as e:
            # Sanitize error message to avoid leaking credentials
            self._last_error = "Request failed"
            logger.warning("Tradier API request failed")
            return None
        except ValueError:
            self._last_error = "Invalid JSON response"
            logger.warning("Tradier API returned invalid JSON")
            return None
    
    def get_price_snapshot(self, symbol: str) -> Optional[PriceSnapshot]:
        """Get price snapshot from Tradier quotes endpoint."""
        if not self._available:
            return None
        
        # Check cache
        if self._cache:
            cached = self._cache.get("price", symbol)
            if cached:
                return cached
        
        # Fetch quote
        data = self._make_request("/markets/quotes", {"symbols": symbol})
        if not data:
            return None
        
        try:
            quotes = data.get("quotes", {})
            quote = quotes.get("quote")
            
            if not quote:
                return None
            
            # Handle single quote vs list
            if isinstance(quote, list):
                quote = quote[0] if quote else None
            
            if not quote:
                return None
            
            snapshot = PriceSnapshot(
                symbol=symbol,
                spot_price=float(quote.get("last", 0) or quote.get("close", 0)),
                timestamp=datetime.now(),
                prev_close=float(quote.get("prevclose", 0)) if quote.get("prevclose") else None,
                day_high=float(quote.get("high", 0)) if quote.get("high") else None,
                day_low=float(quote.get("low", 0)) if quote.get("low") else None,
                historical_ohlc=(),
            )
            
            # Cache result
            if self._cache:
                self._cache.set("price", symbol, snapshot)
            
            return snapshot
            
        except (KeyError, TypeError, ValueError) as e:
            logger.warning(f"Failed to parse Tradier quote for {symbol}")
            return None
    
    def get_volatility_snapshot(self, symbol: str) -> Optional[VolatilitySnapshot]:
        """
        Get volatility snapshot.
        
        Note: Tradier doesn't provide IV rank/percentile directly.
        We extract IV from ATM options and estimate metrics.
        """
        if not self._available:
            return None
        
        # Check cache
        if self._cache:
            cached = self._cache.get("volatility", symbol)
            if cached:
                return cached
        
        # Get expirations first
        expirations = self.get_expirations(symbol)
        if not expirations:
            return None
        
        # Get nearest expiration chain for IV
        nearest_exp = expirations[0]
        chain = self.get_option_chain(symbol, nearest_exp)
        
        if not chain or not chain.calls:
            return None
        
        try:
            # Find ATM option for IV
            atm_call = None
            min_diff = float("inf")
            
            for call in chain.calls:
                diff = abs(call.strike - chain.spot_price)
                if diff < min_diff:
                    min_diff = diff
                    atm_call = call
            
            if not atm_call or not atm_call.implied_volatility:
                return None
            
            iv = atm_call.implied_volatility
            
            snapshot = VolatilitySnapshot(
                symbol=symbol,
                timestamp=datetime.now(),
                iv_current=iv,
                iv_rank=0.5,  # Cannot calculate without historical data
                iv_percentile=0.5,
                hv_20=None,
                term_structure={chain.days_to_expiration: iv},
            )
            
            # Cache result
            if self._cache:
                self._cache.set("volatility", symbol, snapshot)
            
            return snapshot
            
        except (KeyError, TypeError, ValueError):
            logger.warning(f"Failed to calculate volatility for {symbol}")
            return None
    
    def get_option_chain(
        self,
        symbol: str,
        expiration: date,
    ) -> Optional[OptionChainSnapshot]:
        """Get option chain from Tradier."""
        if not self._available:
            return None
        
        cache_key = f"{symbol}_{expiration.isoformat()}"
        
        # Check cache
        if self._cache:
            cached = self._cache.get("chain", cache_key)
            if cached:
                return cached
        
        # Fetch chain
        data = self._make_request("/markets/options/chains", {
            "symbol": symbol,
            "expiration": expiration.isoformat(),
            "greeks": "true",
        })
        
        if not data:
            return None
        
        try:
            options = data.get("options", {})
            option_list = options.get("option", [])
            
            if not option_list:
                return None
            
            # Ensure it's a list
            if isinstance(option_list, dict):
                option_list = [option_list]
            
            calls = []
            puts = []
            
            for opt in option_list:
                contract = self._parse_option_contract(opt, symbol, expiration)
                if contract:
                    if contract.option_type == OptionType.CALL:
                        calls.append(contract)
                    else:
                        puts.append(contract)
            
            if not calls and not puts:
                return None
            
            # Get spot price
            price_snapshot = self.get_price_snapshot(symbol)
            spot = price_snapshot.spot_price if price_snapshot else 0.0
            
            snapshot = OptionChainSnapshot(
                symbol=symbol,
                timestamp=datetime.now(),
                expiration=expiration,
                spot_price=spot,
                calls=calls,
                puts=puts,
            )
            
            # Cache result
            if self._cache:
                self._cache.set("chain", cache_key, snapshot)
            
            return snapshot
            
        except (KeyError, TypeError, ValueError) as e:
            logger.warning(f"Failed to parse Tradier chain for {symbol}")
            return None
    
    def _parse_option_contract(
        self,
        opt: Dict[str, Any],
        underlying: str,
        expiration: date,
    ) -> Optional[OptionContract]:
        """Parse Tradier option data into OptionContract."""
        try:
            opt_type = OptionType.CALL if opt.get("option_type") == "call" else OptionType.PUT
            
            # Extract Greeks if available
            greeks = opt.get("greeks", {}) or {}
            
            return OptionContract(
                symbol=opt.get("symbol", ""),
                underlying=underlying,
                expiration=expiration,
                strike=float(opt.get("strike", 0)),
                option_type=opt_type,
                bid=float(opt.get("bid", 0) or 0),
                ask=float(opt.get("ask", 0) or 0),
                last=float(opt.get("last", 0) or 0),
                volume=int(opt.get("volume", 0) or 0),
                open_interest=int(opt.get("open_interest", 0) or 0),
                implied_volatility=float(greeks.get("mid_iv", 0) or 0),
                delta=float(greeks.get("delta", 0) or 0),
                gamma=float(greeks.get("gamma", 0) or 0),
                theta=float(greeks.get("theta", 0) or 0),
                vega=float(greeks.get("vega", 0) or 0),
            )
        except (KeyError, TypeError, ValueError):
            return None
    
    def get_expirations(self, symbol: str) -> List[date]:
        """Get available expirations from Tradier."""
        if not self._available:
            return []
        
        data = self._make_request("/markets/options/expirations", {
            "symbol": symbol,
        })
        
        if not data:
            return []
        
        try:
            expirations = data.get("expirations", {})
            date_list = expirations.get("date", [])
            
            if not date_list:
                return []
            
            # Ensure it's a list
            if isinstance(date_list, str):
                date_list = [date_list]
            
            result = []
            for d in date_list:
                try:
                    exp = date.fromisoformat(d)
                    result.append(exp)
                except ValueError:
                    continue
            
            return sorted(result)
            
        except (KeyError, TypeError):
            return []
    
    def get_event_snapshot(self) -> Optional[EventSnapshot]:
        """
        Get event snapshot.
        
        Note: Tradier doesn't provide economic calendar data.
        Returns None - use a dedicated event provider.
        """
        return None
    
    def health_check(self) -> dict:
        """Check Tradier API health."""
        result = {
            "provider": self.name,
            "healthy": self._available,
            "has_api_key": self._api_key is not None,
            "sandbox_mode": self._sandbox,
            "last_error": self._last_error,
        }
        
        if not self._available:
            result["message"] = "Credentials not configured"
        elif self._last_error:
            result["message"] = self._last_error
        else:
            result["message"] = "OK"
        
        return result
