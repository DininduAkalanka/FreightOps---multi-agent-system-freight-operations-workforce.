"""TC-01: OIDC token validation, expiry, issuer/audience checks, and MFA enforcement."""

from __future__ import annotations

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from fastapi.testclient import TestClient
from pydantic import SecretStr
from tests.conftest import SeededTenants


def test_tc01_unauthenticated_and_malformed_tokens_return_401(client: TestClient) -> None:
    assert client.get("/api/v1/me").status_code == 401
    bad_jwt = client.get("/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad_jwt.status_code == 401
    assert client.get("/api/v1/memberships").status_code == 401


def test_tc01_expired_wrong_issuer_and_wrong_audience_tokens_rejected(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
) -> None:
    expired = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        ttl_seconds=-10,
    )
    bad_issuer = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        issuer_override="https://evil-issuer.example.invalid",
    )
    bad_aud = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        audience_override="wrong-audience",
    )

    for tok in (expired, bad_issuer, bad_aud):
        res = client.get("/api/v1/me", headers={"Authorization": f"Bearer {tok}"})
        assert res.status_code == 401
        assert res.json()["code"] == "UNAUTHENTICATED"


def test_tc01_privileged_role_without_mfa_is_denied_403(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    no_mfa_admin_token = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=False,
    )
    res = client.post(
        "/api/v1/inbound-aliases",
        headers={
            "Authorization": f"Bearer {no_mfa_admin_token}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
        json={
            "alias_address": "rfq@alpha.example.invalid",
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-alpha-01",
        },
    )
    assert res.status_code == 403
    assert res.json()["code"] == "MFA_REQUIRED"


def test_tc01_valid_mfa_session_and_non_privileged_coordinator_succeed(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    admin_token = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    me_res = client.get("/api/v1/me", headers={"Authorization": f"Bearer {admin_token}"})
    assert me_res.status_code == 200
    assert me_res.headers["cache-control"] == "no-store"
    assert len(me_res.json()["memberships"]) == 1

    coord_no_mfa = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=False,
    )
    alias_list = client.get(
        "/api/v1/inbound-aliases",
        headers={
            "Authorization": f"Bearer {coord_no_mfa}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert alias_list.status_code == 200


def test_tc01_mock_token_route_not_mounted_in_oidc_mode(sqlite_engine) -> None:  # type: ignore[no-untyped-def]
    from app.main import create_app

    prod_like = Settings(
        app_env="staging",
        oidc_mode="oidc",
        model_gateway_mode="disabled",
        secret_key=SecretStr("a" * 32),
        webhook_signing_secret=SecretStr("b" * 32),
        s3_secret_key=SecretStr("c" * 32),
        database_url="sqlite+pysqlite:///:memory:",
    )
    app = create_app(settings=prod_like, engine=sqlite_engine)
    c = TestClient(app)
    res = c.post(
        "/api/v1/auth/mock-token",
        json={"subject": "x", "email": "x@example.invalid", "display_name": "X"},
    )
    assert res.status_code == 404
