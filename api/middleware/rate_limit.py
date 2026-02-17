"""Rate limiting middleware."""
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Callable
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware

from api.config.settings import settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Rate limiting middleware using sliding window."""
    
    def __init__(self, app):
        super().__init__(app)
        self.requests_per_minute: dict[str, list[datetime]] = defaultdict(list)
        self.requests_per_hour: dict[str, list[datetime]] = defaultdict(list)
        self.limit_per_minute = settings.rate_limit_per_minute
        self.limit_per_hour = settings.rate_limit_per_hour
    
    def _get_client_id(self, request: Request) -> str:
        """Get client identifier (IP address or API key)."""
        # Try to get API key from header
        api_key = request.headers.get("X-API-Key")
        if api_key:
            return f"key:{api_key}"
        
        # Fall back to IP address
        client_host = request.client.host if request.client else "unknown"
        return f"ip:{client_host}"
    
    def _cleanup_old_requests(self, requests: list[datetime], window: timedelta):
        """Remove requests outside the time window."""
        cutoff = datetime.now() - window
        return [req_time for req_time in requests if req_time > cutoff]
    
    async def dispatch(self, request: Request, call_next: Callable):
        """Process request with rate limiting."""
        client_id = self._get_client_id(request)
        now = datetime.now()
        
        # Clean up old requests
        self.requests_per_minute[client_id] = self._cleanup_old_requests(
            self.requests_per_minute[client_id],
            timedelta(minutes=1)
        )
        self.requests_per_hour[client_id] = self._cleanup_old_requests(
            self.requests_per_hour[client_id],
            timedelta(hours=1)
        )
        
        # Check limits
        minute_count = len(self.requests_per_minute[client_id])
        hour_count = len(self.requests_per_hour[client_id])
        
        if minute_count >= self.limit_per_minute:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded: {self.limit_per_minute} requests per minute"
            )
        
        if hour_count >= self.limit_per_hour:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded: {self.limit_per_hour} requests per hour"
            )
        
        # Record request
        self.requests_per_minute[client_id].append(now)
        self.requests_per_hour[client_id].append(now)
        
        # Process request
        response = await call_next(request)
        
        # Add rate limit headers
        response.headers["X-RateLimit-Limit-Minute"] = str(self.limit_per_minute)
        response.headers["X-RateLimit-Remaining-Minute"] = str(
            self.limit_per_minute - minute_count - 1
        )
        response.headers["X-RateLimit-Limit-Hour"] = str(self.limit_per_hour)
        response.headers["X-RateLimit-Remaining-Hour"] = str(
            self.limit_per_hour - hour_count - 1
        )
        
        return response

