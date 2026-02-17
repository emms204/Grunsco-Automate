"""Monitoring middleware for metrics and logging."""
import time
import logging
import json
from typing import Callable
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from fastapi.background import BackgroundTasks

from api.config.settings import settings

logger = logging.getLogger(__name__)

# Endpoints to exclude from APICallLog
EXCLUDED_ENDPOINTS = ["/health", "/docs", "/redoc", "/openapi.json", "/favicon.ico"]


class MonitoringMiddleware(BaseHTTPMiddleware):
    """Middleware for request monitoring and metrics."""
    
    def __init__(self, app):
        super().__init__(app)
        self.request_count = 0
        self.error_count = 0
        self.total_response_time = 0.0
    
    async def dispatch(self, request: Request, call_next: Callable):
        """Process request with monitoring."""
        start_time = time.time()
        self.request_count += 1
        
        # Skip logging for excluded endpoints
        should_log_api_call = request.url.path not in EXCLUDED_ENDPOINTS
        
        # Capture request body if logging
        request_payload = {}
        if should_log_api_call and request.method in ["POST", "PUT", "PATCH"]:
            try:
                body_bytes = await request.body()
                if body_bytes:
                    request_payload = json.loads(body_bytes)
                # Recreate request body for downstream handlers
                async def receive():
                    return {"type": "http.request", "body": body_bytes}
                request._receive = receive
            except (json.JSONDecodeError, ValueError):
                request_payload = {}
        
        # Log request
        logger.info(
            f"{request.method} {request.url.path} - "
            f"Client: {request.client.host if request.client else 'unknown'}"
        )
        
        response_status = 200
        response_payload = None
        error_message = None
        
        try:
            # Process request
            response = await call_next(request)
            
            # Calculate response time
            response_time = time.time() - start_time
            latency_ms = int(response_time * 1000)
            self.total_response_time += response_time
            response_status = response.status_code
            
            # Note: We don't capture response body here to avoid complexity
            # Response payload can be logged separately if needed
            response_payload = None
            
            # Add monitoring headers
            response.headers["X-Response-Time"] = f"{response_time:.3f}s"
            response.headers["X-Request-Count"] = str(self.request_count)
            
            # Log response
            logger.info(
                f"{request.method} {request.url.path} - "
                f"Status: {response.status_code} - "
                f"Time: {response_time:.3f}s"
            )
            
            # Log API call to database (non-blocking)
            if should_log_api_call:
                await self._log_api_call(
                    request=request,
                    request_payload=request_payload,
                    response_status=response_status,
                    response_payload=response_payload,
                    latency_ms=latency_ms,
                    error_message=None
                )
            
            return response
            
        except Exception as e:
            self.error_count += 1
            response_time = time.time() - start_time
            latency_ms = int(response_time * 1000)
            error_message = str(e)
            
            logger.error(
                f"{request.method} {request.url.path} - "
                f"Error: {str(e)} - "
                f"Time: {response_time:.3f}s"
            )
            
            # Log API call to database (non-blocking) even on error
            if should_log_api_call:
                await self._log_api_call(
                    request=request,
                    request_payload=request_payload,
                    response_status=500,
                    response_payload=None,
                    latency_ms=latency_ms,
                    error_message=error_message
                )
            
            raise
    
    async def _log_api_call(
        self,
        request: Request,
        request_payload: dict,
        response_status: int,
        response_payload: dict | None,
        latency_ms: int,
        error_message: str | None
    ):
        """Log API call to APICallLog table (non-blocking, errors are ignored)."""
        try:
            from api.core.database import async_session_maker
            from api.models.database import APICallLog, ReviewIngestion
            from sqlalchemy import select
            from datetime import datetime
            
            # Check if database is initialized
            if not async_session_maker:
                return  # Database not initialized
            
            async with async_session_maker() as session:
                # Extract review_id from request/response if available
                review_fk = None
                review_id = None
                
                # Try to get review_id from request payload
                if isinstance(request_payload, dict):
                    review_id = request_payload.get("review_id") or request_payload.get("reviewer_id")
                
                # Try to get review_id from response payload
                if not review_id and isinstance(response_payload, dict):
                    review_id = response_payload.get("review_id")
                
                # Lookup review_fk if review_id found
                if review_id:
                    try:
                        result = await session.execute(
                            select(ReviewIngestion.id).where(ReviewIngestion.review_id == review_id)
                        )
                        review_fk = result.scalar_one_or_none()
                    except Exception:
                        pass  # Ignore lookup errors
                
                # Create API call log entry
                api_call_log = APICallLog(
                    review_fk=review_fk,
                    endpoint=request.url.path,
                    method=request.method,
                    request_payload=request_payload or {},
                    response_status=response_status,
                    response_payload=response_payload,
                    latency_ms=latency_ms,
                    cached=False,  # Could be enhanced to check cache
                    error_message=error_message,
                    created_at=datetime.utcnow()
                )
                
                session.add(api_call_log)
                await session.commit()
                
        except Exception as e:
            # Silently ignore logging errors to not break API
            logger.debug(f"Failed to log API call to database: {e}")
    
    def get_metrics(self) -> dict:
        """Get current metrics."""
        avg_response_time = (
            self.total_response_time / self.request_count
            if self.request_count > 0
            else 0.0
        )
        return {
            "total_requests": self.request_count,
            "total_errors": self.error_count,
            "average_response_time": f"{avg_response_time:.3f}s",
            "error_rate": (
                self.error_count / self.request_count
                if self.request_count > 0
                else 0.0
            )
        }

