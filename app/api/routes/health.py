"""Health and readiness check endpoints."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.dependencies import get_app_settings, get_database_manager
from app.config import Settings
from app.database.connection import DatabaseProtocol

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Structured service health response."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Structured readiness probe including database connectivity."""

    status: Literal["ready", "degraded"]
    database_configured: bool
    database_connected: bool
    timestamp: datetime


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def health_check(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> HealthResponse:
    """Return current service status and non-sensitive runtime metadata."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


@router.get("/health/ready", response_model=ReadinessResponse, summary="Service readiness check")
async def readiness_check(
    database: Annotated[DatabaseProtocol, Depends(get_database_manager)],
) -> ReadinessResponse:
    """Verify database connectivity when database URL is configured."""
    if not database.is_configured:
        return ReadinessResponse(
            status="degraded",
            database_configured=False,
            database_connected=False,
            timestamp=datetime.now(UTC),
        )
    try:
        ok = await database.health_check()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database readiness check failed.",
        ) from exc

    return ReadinessResponse(
        status="ready" if ok else "degraded",
        database_configured=True,
        database_connected=ok,
        timestamp=datetime.now(UTC),
    )
