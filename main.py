"""FastAPI application setup."""
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config.settings import settings
from api.middleware.rate_limit import RateLimitMiddleware
from api.middleware.monitoring import MonitoringMiddleware
from api.routes import classification, response, health, process, prepare_slack, store_analytics, batch_processing
from api.core.database import init_db, close_db

# Configure structured logging
import json
import sys

class StructuredFormatter(logging.Formatter):
    """Formatter that outputs structured JSON logs."""
    
    def format(self, record):
        log_data = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        
        # Add extra fields if present
        if hasattr(record, "request_id"):
            log_data["request_id"] = record.request_id
        if hasattr(record, "review_id"):
            log_data["review_id"] = record.review_id
        if hasattr(record, "step"):
            log_data["step"] = record.step
        if hasattr(record, "error_type"):
            log_data["error_type"] = record.error_type
        
        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)
        
        return json.dumps(log_data)

# Configure logging
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(StructuredFormatter())
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    handlers=[handler]
)

# Create FastAPI app
app = FastAPI(
    title=settings.api_title,
    version=settings.api_version,
    docs_url="/docs",
    redoc_url="/redoc"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rate limiting middleware
app.add_middleware(RateLimitMiddleware)

# Monitoring middleware
app.add_middleware(MonitoringMiddleware)

# Include routers
app.include_router(classification.router, prefix=settings.api_prefix)
app.include_router(response.router, prefix=settings.api_prefix)
app.include_router(health.router, prefix=settings.api_prefix)
app.include_router(process.router, prefix=settings.api_prefix)
app.include_router(prepare_slack.router, prefix=settings.api_prefix)
app.include_router(store_analytics.router, prefix=settings.api_prefix)
app.include_router(batch_processing.router, prefix=settings.api_prefix)


@app.on_event("startup")
async def startup_event():
    """Startup event handler."""
    logging.info(f"Starting {settings.api_title} v{settings.api_version}")
    logging.info(f"API prefix: {settings.api_prefix}")
    
    # Initialize database connection pool
    if settings.database_url:
        await init_db()
        logging.info("Database connection pool initialized")
    else:
        logging.warning("Database URL not configured - database operations will fail")


@app.on_event("shutdown")
async def shutdown_event():
    """Shutdown event handler."""
    logging.info("Shutting down API")
    
    # Close database connection pool
    await close_db()
    logging.info("Database connection pool closed")

