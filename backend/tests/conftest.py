"""Pytest fixtures for FreightOps AI backend tests (synthetic test environment only)."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated synthetic test settings."""
    return Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """FastAPI TestClient configured with synthetic test settings."""
    app = create_app(settings=test_settings)
    return TestClient(app)
