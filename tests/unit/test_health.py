"""Unit tests for the FastAPI health check endpoint."""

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
