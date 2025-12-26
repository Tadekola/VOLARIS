"""
Market Data Cache

Simple in-memory TTL-based cache for market data snapshots.
Optional and can be disabled via configuration.
"""

import time
from dataclasses import dataclass, field
from typing import Any, Optional, Dict


@dataclass
class CacheEntry:
    """Single cache entry with TTL tracking."""
    
    value: Any
    """Cached value."""
    
    created_at: float
    """Unix timestamp when entry was created."""
    
    ttl_seconds: float
    """Time-to-live in seconds."""
    
    @property
    def is_expired(self) -> bool:
        """Whether this entry has expired."""
        return time.time() > (self.created_at + self.ttl_seconds)
    
    @property
    def age_seconds(self) -> float:
        """Age of this entry in seconds."""
        return time.time() - self.created_at


@dataclass
class CacheConfig:
    """Cache configuration."""
    
    enabled: bool = True
    """Whether caching is enabled."""
    
    price_ttl_seconds: float = 60.0
    """TTL for price snapshots (1 minute)."""
    
    volatility_ttl_seconds: float = 300.0
    """TTL for volatility snapshots (5 minutes)."""
    
    chain_ttl_seconds: float = 60.0
    """TTL for option chain snapshots (1 minute)."""
    
    event_ttl_seconds: float = 3600.0
    """TTL for event snapshots (1 hour)."""
    
    max_entries: int = 1000
    """Maximum cache entries before cleanup."""


DEFAULT_CACHE_CONFIG = CacheConfig()


class MarketDataCache:
    """
    Simple in-memory cache for market data.
    
    Thread-safe for basic operations.
    Automatically expires entries based on TTL.
    """
    
    def __init__(self, config: CacheConfig = DEFAULT_CACHE_CONFIG):
        self.config = config
        self._cache: Dict[str, CacheEntry] = {}
        self._hits = 0
        self._misses = 0
    
    def _make_key(self, category: str, *args) -> str:
        """Generate cache key from category and arguments."""
        parts = [category] + [str(a) for a in args]
        return ":".join(parts)
    
    def get(self, category: str, *args) -> Optional[Any]:
        """
        Get value from cache.
        
        Returns None if not found or expired.
        """
        if not self.config.enabled:
            return None
        
        key = self._make_key(category, *args)
        entry = self._cache.get(key)
        
        if entry is None:
            self._misses += 1
            return None
        
        if entry.is_expired:
            del self._cache[key]
            self._misses += 1
            return None
        
        self._hits += 1
        return entry.value
    
    def set(self, category: str, value: Any, *args, ttl: Optional[float] = None) -> None:
        """
        Set value in cache.
        
        Args:
            category: Cache category (price, volatility, chain, event)
            value: Value to cache
            *args: Additional key components
            ttl: Override TTL (uses category default if not specified)
        """
        if not self.config.enabled:
            return
        
        # Determine TTL
        if ttl is None:
            ttl = self._get_default_ttl(category)
        
        key = self._make_key(category, *args)
        self._cache[key] = CacheEntry(
            value=value,
            created_at=time.time(),
            ttl_seconds=ttl,
        )
        
        # Cleanup if too many entries
        if len(self._cache) > self.config.max_entries:
            self._cleanup()
    
    def _get_default_ttl(self, category: str) -> float:
        """Get default TTL for a category."""
        ttls = {
            "price": self.config.price_ttl_seconds,
            "volatility": self.config.volatility_ttl_seconds,
            "chain": self.config.chain_ttl_seconds,
            "event": self.config.event_ttl_seconds,
        }
        return ttls.get(category, 60.0)
    
    def _cleanup(self) -> int:
        """Remove expired entries. Returns count removed."""
        expired_keys = [
            key for key, entry in self._cache.items()
            if entry.is_expired
        ]
        for key in expired_keys:
            del self._cache[key]
        return len(expired_keys)
    
    def invalidate(self, category: str, *args) -> bool:
        """
        Invalidate a specific cache entry.
        
        Returns True if entry was removed.
        """
        key = self._make_key(category, *args)
        if key in self._cache:
            del self._cache[key]
            return True
        return False
    
    def clear(self) -> int:
        """Clear all cache entries. Returns count cleared."""
        count = len(self._cache)
        self._cache.clear()
        return count
    
    @property
    def stats(self) -> dict:
        """Get cache statistics."""
        total_requests = self._hits + self._misses
        hit_rate = self._hits / total_requests if total_requests > 0 else 0
        
        return {
            "enabled": self.config.enabled,
            "entries": len(self._cache),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": f"{hit_rate:.1%}",
        }
