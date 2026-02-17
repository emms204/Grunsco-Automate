"""Caching service for API responses."""
import hashlib
import json
from typing import Optional, Any
from datetime import datetime, timedelta
from functools import wraps

from api.config.settings import settings


class CacheService:
    """Simple in-memory cache service."""
    
    def __init__(self):
        self._cache: dict[str, tuple[Any, datetime]] = {}
        self.enabled = settings.cache_enabled
        self.ttl = timedelta(seconds=settings.cache_ttl_seconds)
    
    def _generate_key(self, prefix: str, data: dict) -> str:
        """Generate cache key from data."""
        data_str = json.dumps(data, sort_keys=True)
        hash_obj = hashlib.md5(data_str.encode())
        return f"{prefix}:{hash_obj.hexdigest()}"
    
    def get(self, key: str) -> Optional[Any]:
        """Get value from cache if not expired."""
        if not self.enabled:
            return None
        
        if key not in self._cache:
            return None
        
        value, expiry = self._cache[key]
        if datetime.now() > expiry:
            del self._cache[key]
            return None
        
        return value
    
    def set(self, key: str, value: Any) -> None:
        """Set value in cache with TTL."""
        if not self.enabled:
            return
        
        expiry = datetime.now() + self.ttl
        self._cache[key] = (value, expiry)
    
    def clear(self) -> None:
        """Clear all cache entries."""
        self._cache.clear()
    
    def cleanup_expired(self) -> None:
        """Remove expired entries."""
        now = datetime.now()
        expired_keys = [
            key for key, (_, expiry) in self._cache.items()
            if now > expiry
        ]
        for key in expired_keys:
            del self._cache[key]


# Global cache instance
cache_service = CacheService()


def cached(prefix: str):
    """Decorator for caching function results."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Generate cache key from function arguments
            cache_key = cache_service._generate_key(prefix, kwargs)
            
            # Try to get from cache
            cached_result = cache_service.get(cache_key)
            if cached_result is not None:
                return cached_result, True  # Return cached value and flag
            
            # Call function and cache result
            result = await func(*args, **kwargs)
            cache_service.set(cache_key, result)
            return result, False  # Return new value and flag
        
        return wrapper
    return decorator

