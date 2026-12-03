"""M0 smoke tests for health, readiness, security headers, and RFC 9457 error handling."""

from __future__ import annotations

from app.core.errors import AppProblemError, FieldErrorDetail
from fastapi.testclient import TestClient


def test_healthz_returns_ok_and_security_headers(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "m0-trace-123"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "freightops-api",
        "version": "0.1.0",
    }
    assert response.headers["X-Request-ID"] == "m0-trace-123"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_capabilities_reports_p0_mock_adapters_and_deferred_flags_disabled(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/system/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["phase"] == "P0-M2"
    assert body["adapters"]["oidc"] == "mock"
    assert body["adapters"]["model_gateway"] == "mock"
    assert body["deferred_features"] == {
        "outbound_send": False,
        "native_mail": False,
        "carrier_tracking": False,
        "invoice_reconciliation": False,
    }


def test_readyz_degrades_gracefully_when_db_unavailable(client: TestClient) -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ready", "degraded"}
    assert "database" in body["checks"]


def test_unknown_route_returns_rfc9457_problem_json(client: TestClient) -> None:
    response = client.get("/api/v1/nonexistent")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["status"] == 404
    assert body["code"] == "HTTP_404"
    assert "trace_id" in body


def test_app_problem_error_renders_rfc9457_payload(client: TestClient) -> None:
    @client.app.get("/_test_problem")  # type: ignore[union-attr]
    def _raise_problem() -> None:
        raise AppProblemError(
            status_code=422,
            code="RATE_UNAVAILABLE",
            title="No eligible approved rate",
            detail="Select a valid rate.",
            errors=[FieldErrorDetail(field="rate_version_id", reason="expired")],
        )

    response = client.get("/_test_problem")
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == "RATE_UNAVAILABLE"
    assert body["errors"] == [{"field": "rate_version_id", "reason": "expired"}]
