"""
LegalMind AI – Database Engine & Session Management
Async SQLAlchemy with connection pooling and session lifecycle.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""
    pass


def create_engine() -> AsyncEngine:
    """
    Create the async SQLAlchemy engine with optimized pool settings.
    Uses NullPool for testing to avoid connection issues.
    """
    pool_kwargs = {}
    if settings.app_env == "testing":
        pool_kwargs["poolclass"] = NullPool
    else:
        pool_kwargs["pool_size"] = settings.database_pool_size
        pool_kwargs["max_overflow"] = settings.database_max_overflow
        pool_kwargs["pool_pre_ping"] = True
        pool_kwargs["pool_recycle"] = 3600

    return create_async_engine(
        settings.database_url,
        echo=settings.debug,
        future=True,
        **pool_kwargs,
    )


# Global engine instance
engine: AsyncEngine = create_engine()

# Session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency that yields a database session.
    Automatically handles commit/rollback/close.

    Usage:
        @router.get("/")
        async def endpoint(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error("Database session error", error=str(exc))
            raise
        finally:
            await session.close()


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[AsyncSession, None]:
    """Context manager for database sessions outside of FastAPI DI."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error("Database context error", error=str(exc))
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """
    Initialize the database by creating all tables.
    Called at application startup.
    """
    from app.models import user, chat, document, analytics  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized", tables=list(Base.metadata.tables.keys()))


async def close_db() -> None:
    """Dispose the engine connection pool. Called at shutdown."""
    await engine.dispose()
    logger.info("Database connection pool closed")
