"""Database connection and session management for async operations."""
import logging
from contextvars import ContextVar
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    create_async_engine,
    async_sessionmaker,
    AsyncEngine
)
from sqlalchemy.orm import declarative_base
from sqlalchemy.pool import NullPool

from api.config.settings import settings

logger = logging.getLogger(__name__)

# Context variable for request ID
request_id: ContextVar[str] = ContextVar('request_id', default='unknown')

# Base class for models
Base = declarative_base()

# Global engine and session factory
engine: AsyncEngine | None = None
async_session_maker: async_sessionmaker[AsyncSession] | None = None


async def init_db() -> None:
    """Initialize database connection pool."""
    global engine, async_session_maker
    
    if engine is not None:
        return
    
    # Check if database URL is configured
    if not settings.database_url:
        raise ValueError("Database URL not configured. Set DATABASE_URL environment variable.")
    
    # Convert postgresql:// to postgresql+asyncpg://
    database_url = settings.database_url
    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif not database_url.startswith("postgresql+asyncpg://"):
        raise ValueError(f"Invalid database URL format: {database_url}. Must start with postgresql:// or postgresql+asyncpg://")
    
    # Create async engine with connection pooling
    engine = create_async_engine(
        database_url,
        pool_size=10,  # Number of connections to maintain
        max_overflow=20,  # Additional connections beyond pool_size
        pool_pre_ping=True,  # Verify connections before using
        echo=settings.log_level == "DEBUG",  # Log SQL queries in debug mode
        poolclass=NullPool if "sqlite" in database_url else None
    )
    
    # Create session factory
    async_session_maker = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False
    )
    
    logger.info("Database connection pool initialized", extra={
        "pool_size": 10,
        "max_overflow": 20
    })


async def close_db() -> None:
    """Close database connection pool."""
    global engine
    
    if engine is not None:
        await engine.dispose()
        engine = None
        logger.info("Database connection pool closed")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Dependency for getting database session.
    
    Usage:
        @router.post("/endpoint")
        async def endpoint(db: AsyncSession = Depends(get_db)):
            ...
    """
    if async_session_maker is None:
        await init_db()
    
    async with async_session_maker() as session:
        try:
            req_id = request_id.get()
            logger.debug("Database session acquired", extra={
                "request_id": req_id
            })
            yield session
            await session.commit()
            logger.debug("Database session committed", extra={
                "request_id": req_id
            })
        except Exception as e:
            await session.rollback()
            req_id = request_id.get()
            logger.error("Database session rollback", extra={
                "request_id": req_id,
                "error": str(e)
            }, exc_info=True)
            raise
        finally:
            await session.close()
            logger.debug("Database session closed", extra={
                "request_id": request_id.get()
            })

