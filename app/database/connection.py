"""Database connection interface and lazy SQLAlchemy manager skeleton."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Protocol, runtime_checkable

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.exceptions import DatabaseError


@runtime_checkable
class DatabaseProtocol(Protocol):
    """Protocol abstracting async database session lifecycle for dependency injection."""

    @property
    def is_configured(self) -> bool:
        """Return True when database credentials/URL have been supplied."""
        ...

    @asynccontextmanager
    def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async database session."""
        ...

    async def health_check(self) -> bool:
        """Verify database connectivity."""
        ...

    async def dispose(self) -> None:
        """Close pooled connections cleanly."""
        ...


class DatabaseManager:
    """Placeholder async database manager backed by SQLAlchemy for Supabase PostgreSQL."""

    def __init__(self, *, database_url: str | None = None, echo: bool = False) -> None:
        self._database_url = database_url
        self._echo = echo
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None

    @property
    def is_configured(self) -> bool:
        """Return True when a database connection URL is present."""
        return bool(self._database_url and self._database_url.strip())

    def _ensure_engine(self) -> async_sessionmaker[AsyncSession]:
        if not self.is_configured or self._database_url is None:
            raise DatabaseError("Database connection URL is not configured.")
        if self._engine is None:
            self._engine = create_async_engine(self._database_url, echo=self._echo)
            self._session_factory = async_sessionmaker(
                bind=self._engine,
                expire_on_commit=False,
            )
        assert self._session_factory is not None
        return self._session_factory

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async SQLAlchemy session when configured."""
        session_factory = self._ensure_engine()
        async with session_factory() as db_session:
            yield db_session

    async def health_check(self) -> bool:
        """Placeholder database connectivity check."""
        raise NotImplementedError("Database health check is not yet implemented.")

    async def dispose(self) -> None:
        """Dispose the underlying async engine if initialized."""
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None
