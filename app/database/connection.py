"""Async SQLAlchemy connection manager for Supabase PostgreSQL and SQLite tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Protocol, runtime_checkable

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.exceptions import DatabaseError
from app.database.models import Base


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
    """Async SQLAlchemy engine and session manager for Supabase PostgreSQL."""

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
            is_sqlite = self._database_url.startswith("sqlite")
            engine_kwargs: dict[str, Any] = {"echo": self._echo}
            if not is_sqlite:
                engine_kwargs["pool_pre_ping"] = True
                if ":6543" in self._database_url:
                    engine_kwargs["connect_args"] = {"statement_cache_size": 0}

            self._engine = create_async_engine(self._database_url, **engine_kwargs)
            if is_sqlite:

                @event.listens_for(self._engine.sync_engine, "connect")
                def _enable_sqlite_fks(dbapi_connection: Any, _: Any) -> None:
                    cursor = dbapi_connection.cursor()
                    cursor.execute("PRAGMA foreign_keys=ON")
                    cursor.close()

            self._session_factory = async_sessionmaker(
                bind=self._engine,
                expire_on_commit=False,
            )
        assert self._session_factory is not None
        return self._session_factory

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async SQLAlchemy session with automatic rollback on failure."""
        session_factory = self._ensure_engine()
        async with session_factory() as db_session:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise

    async def create_all_tables(self) -> None:
        """Create ORM tables directly (intended for test databases)."""
        self._ensure_engine()
        assert self._engine is not None
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def health_check(self) -> bool:
        """Verify live database connectivity using ``SELECT 1``."""
        async with self.session() as db_session:
            result = await db_session.execute(text("SELECT 1"))
            return result.scalar() == 1

    async def dispose(self) -> None:
        """Dispose the underlying async engine if initialized."""
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None
