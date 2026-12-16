"""Shared pytest fixtures for DukaanLedger test suites."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated Settings instance independent of any local `.env` file."""
    return Settings(
        _env_file=None,
        app_env="test",
        debug=False,
        log_level="DEBUG",
        log_format="json",
    )


@pytest.fixture
def client(test_settings: Settings) -> Iterator[TestClient]:
    """Provide a FastAPI TestClient wired with isolated test settings."""
    application = create_app(settings=test_settings)
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def clear_settings_cache() -> Iterator[None]:
    """Ensure cached settings do not leak between tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
