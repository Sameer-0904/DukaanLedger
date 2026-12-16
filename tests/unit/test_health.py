"""Unit tests for the FastAPI health and readiness endpoints."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.mark.unit
def test_health_endpoint_returns_ok(client: TestClient) -> None:
    """GET /health should return 200 OK with structured metadata."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "DukaanLedger"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "test"

    parsed_timestamp = datetime.fromisoformat(payload["timestamp"])
    assert parsed_timestamp.tzinfo is not None


@pytest.mark.unit
def test_health_endpoint_reflects_injected_settings() -> None:
    """Health endpoint should use dependency-injected Settings without external creds."""
    custom_settings = Settings(
        _env_file=None,
        app_name="DukaanLedger-Staging",
        app_version="0.2.0-dev",
        app_env="staging",
    )
    application = create_app(settings=custom_settings)

    with TestClient(application) as custom_client:
        response = custom_client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "DukaanLedger-Staging"
    assert payload["version"] == "0.2.0-dev"
    assert payload["environment"] == "staging"


@pytest.mark.unit
def test_readiness_endpoint_reports_degraded_without_database(client: TestClient) -> None:
    """GET /health/ready should report degraded when DATABASE_URL is unset."""
    response = client.get("/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database_configured"] is False
    assert payload["database_connected"] is False


@pytest.mark.unit
def test_readiness_endpoint_reports_ready_with_sqlite_database() -> None:
    """GET /health/ready should verify live SQL SELECT 1 when database is configured."""
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
    )
    application = create_app(settings=settings)
    with TestClient(application) as db_client:
        response = db_client.get("/health/ready")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["database_configured"] is True
    assert payload["database_connected"] is True
