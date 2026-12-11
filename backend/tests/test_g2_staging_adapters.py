"""G2 Staging Adapter contracts & security tests (OIDC JWKS, S3 SigV4, HTTP Model Gateway, SSRF)."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import jwt
import pytest
from app.auth.dependencies import get_oidc_verifier
from app.auth.oidc_jwks import JWKS_OIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.core.errors import AppProblemError
from app.core.network import validate_outbound_url
from app.documents.models import StoredObject
from app.documents.storage import S3QuarantineStorageAdapter, build_storage_adapter
from app.inbox.models import Email
from app.inquiries.gateway import MAX_MODEL_GATEWAY_RESPONSE_BYTES, HttpModelGatewayAdapter
from app.inquiries.service import extract_inquiry_from_email
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool


def _generate_rsa_jwk(kid: str) -> tuple[rsa.RSAPrivateKey, dict[str, object]]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_obj = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(priv.public_key()))
    jwk_obj["kid"] = kid
    jwk_obj["use"] = "sig"
    jwk_obj["alg"] = "RS256"
    return priv, jwk_obj


# --- 1. SSRF & Outbound URL Validation (SEC-05) ---


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://llm.example.com/v1/extract",
        "https://user:pass@llm.example.com/v1/extract",
        "https://evil.example.org/v1/extract",
        "https://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/v1/extract",
        "https://10.0.1.25/v1/extract",
        "ftp://llm.example.com/file",
    ],
)
def test_ssrf_and_allowlist_blocks_unsafe_urls(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_outbound_url(
            bad_url,
            allowed_hosts=["llm.example.com", "169.254.169.254", "127.0.0.1", "10.0.1.25"],
            require_https=True,
            allow_private_ips=False,
        )


def test_staging_config_enforces_https_allowlist_and_key_for_http_gateway() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="staging",
            oidc_mode="oidc",
            model_gateway_mode="http",
            model_gateway_url="http://llm.example.com/extract",
            model_gateway_allowed_hosts=["llm.example.com"],
            model_gateway_api_key=SecretStr("real-api-key-value"),
            secret_key=SecretStr("a" * 32),
            webhook_signing_secret=SecretStr("b" * 32),
            s3_secret_key=SecretStr("c" * 32),
        )

    with pytest.raises(ValidationError):
        Settings(
            app_env="staging",
            oidc_mode="oidc",
            storage_mode="s3",
            s3_endpoint_url="http://minio.internal:9000",
            model_gateway_mode="disabled",
            secret_key=SecretStr("a" * 32),
            webhook_signing_secret=SecretStr("b" * 32),
            s3_secret_key=SecretStr("c" * 32),
        )


# --- 2. OIDC JWKS Verifier Adapter (FR-01, SEC-01, ADR-010) ---


def test_jwks_oidc_verifier_validates_rs256_mfa_and_rotates_keys() -> None:
    priv1, jwk1 = _generate_rsa_jwk("kid-1")
    priv2, jwk2 = _generate_rsa_jwk("kid-2")
    active_keys = [jwk1]
    fetch_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal fetch_count
        fetch_count += 1
        assert str(request.url) == "https://idp.example.invalid/.well-known/jwks.json"
        return httpx.Response(200, json={"keys": list(active_keys)})

    settings = Settings(
        app_env="test",
        oidc_mode="oidc",
        oidc_issuer_url="https://idp.example.invalid",
        oidc_audience="freightops-staging",
        oidc_jwks_url="https://idp.example.invalid/.well-known/jwks.json",
        database_url="sqlite+pysqlite:///:memory:",
    )
    adapter = JWKS_OIDCAdapter(
        settings, http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )

    now = int(time.time())
    valid_token = jwt.encode(
        {
            "iss": "https://idp.example.invalid",
            "aud": "freightops-staging",
            "sub": "oidc-user-1",
            "email": "Reviewer@Acme.example.invalid",
            "name": "Acme OIDC Reviewer",
            "email_verified": True,
            "amr": ["pwd", "mfa"],
            "iat": now,
            "exp": now + 600,
        },
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )
    identity = adapter.verify_bearer_token(valid_token)
    assert identity.subject == "oidc-user-1"
    assert identity.email == "reviewer@acme.example.invalid"
    assert identity.mfa_verified is True
    assert identity.email_verified is True
    assert fetch_count == 1

    # Negative: expired, wrong audience, HS256 alg confusion, unknown signature
    expired = jwt.encode(
        {
            "iss": "https://idp.example.invalid",
            "aud": "freightops-staging",
            "sub": "oidc-user-1",
            "email": "reviewer@acme.example.invalid",
            "iat": now - 600,
            "exp": now - 120,
        },
        priv1,
        algorithm="RS256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(AppProblemError):
        adapter.verify_bearer_token(expired)

    hs256_forgery = jwt.encode(
        {
            "iss": "https://idp.example.invalid",
            "aud": "freightops-staging",
            "sub": "oidc-user-1",
            "email": "reviewer@acme.example.invalid",
            "iat": now,
            "exp": now + 300,
        },
        "hmac-secret-key-at-least-32-bytes!",
        algorithm="HS256",
        headers={"kid": "kid-1"},
    )
    with pytest.raises(AppProblemError):
        adapter.verify_bearer_token(hs256_forgery)

    # Key rotation: IdP publishes kid-2, adapter refreshes once automatically
    active_keys.append(jwk2)
    rotated_token = jwt.encode(
        {
            "iss": "https://idp.example.invalid",
            "aud": "freightops-staging",
            "sub": "oidc-user-2",
            "email": "coord@acme.example.invalid",
            "amr": ["pwd"],
            "iat": now,
            "exp": now + 600,
        },
        priv2,
        algorithm="RS256",
        headers={"kid": "kid-2"},
    )
    rotated_identity = adapter.verify_bearer_token(rotated_token)
    assert rotated_identity.subject == "oidc-user-2"
    assert rotated_identity.mfa_verified is False
    # Not stated by the provider, so never assumed.
    assert rotated_identity.email_verified is False
    assert fetch_count == 2

    # Verify wiring inside FastAPI app via TestClient
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    from app.core.database import Base

    Base.metadata.create_all(engine)
    app = create_app(settings=settings, engine=engine)
    app.dependency_overrides[get_oidc_verifier] = lambda: adapter
    client = TestClient(app)
    me_res = client.get("/api/v1/me", headers={"Authorization": f"Bearer {valid_token}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "reviewer@acme.example.invalid"
    assert me_res.json()["mfa_verified"] is True


# --- 3. S3 Quarantine Storage Adapter (FR-05, SEC-04, TC-33) ---


def test_s3_quarantine_storage_sigv4_put_get_and_tenant_boundaries() -> None:
    buckets: dict[str, dict[str, bytes]] = {}
    observed_auth: list[str] = []

    def s3_handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization", "")
        observed_auth.append(auth)
        assert auth.startswith("AWS4-HMAC-SHA256 ")
        assert "x-amz-content-sha256" in request.headers
        assert "x-amz-date" in request.headers

        parts = [p for p in request.url.path.split("/") if p]
        bucket = parts[0]
        if len(parts) == 1:
            if request.method == "HEAD":
                return httpx.Response(200 if bucket in buckets else 404)
            if request.method == "PUT":
                buckets.setdefault(bucket, {})
                return httpx.Response(200)
        key = "/".join(parts[1:])
        if bucket not in buckets:
            return httpx.Response(404)
        if request.method == "PUT":
            buckets[bucket][key] = request.content
            return httpx.Response(200)
        if request.method == "GET":
            blob = buckets[bucket].get(key)
            return httpx.Response(404) if blob is None else httpx.Response(200, content=blob)
        return httpx.Response(405)

    adapter = S3QuarantineStorageAdapter(
        endpoint_url="http://minio:9000",
        bucket_name="freightops-quarantine",
        access_key="synthetic-minio-key",
        secret_key="synthetic-minio-secret",
        signing_secret="local-test-signing-secret-0001",
        require_https=False,
        allow_private_ips=True,
        http_client=httpx.Client(transport=httpx.MockTransport(s3_handler)),
    )
    adapter.ensure_bucket()
    adapter.ensure_bucket()

    tenant_a = uuid.uuid4()
    tenant_b = uuid.uuid4()
    payload = b"%PDF-1.4\nsynthetic quarantined document"
    stored = adapter.put_object(tenant_id=tenant_a, data=payload)
    assert stored.object_key.startswith(f"{tenant_a}/")
    assert stored.size_bytes == len(payload)
    assert adapter.get_object(tenant_id=tenant_a, object_key=stored.object_key) == payload

    with pytest.raises(PermissionError):
        adapter.get_object(tenant_id=tenant_b, object_key=stored.object_key)
    with pytest.raises(PermissionError):
        adapter.get_object(tenant_id=tenant_a, object_key=f"{tenant_a}/../{tenant_b}/secret")
    with pytest.raises(FileNotFoundError):
        adapter.get_object(tenant_id=tenant_a, object_key=f"{tenant_a}/nonexistent")

    tok = adapter.issue_signed_token(
        tenant_id=tenant_a, object_id=tenant_b, purpose="upload", ttl_seconds=120
    )
    assert adapter.verify_signed_token(
        tok, expected_tenant_id=tenant_a, expected_object_id=tenant_b, expected_purpose="upload"
    )
    assert not adapter.verify_signed_token(
        tok, expected_tenant_id=tenant_b, expected_object_id=tenant_b, expected_purpose="upload"
    )

    # Verify factory instantiation & capabilities response
    s3_settings = Settings(
        app_env="test",
        storage_mode="s3",
        s3_endpoint_url="https://s3.example.invalid",
        s3_bucket_name="freightops-quarantine",
        s3_access_key=SecretStr("ak"),
        s3_secret_key=SecretStr("sk" * 20),
        database_url="sqlite+pysqlite:///:memory:",
    )
    built = build_storage_adapter(s3_settings)
    assert isinstance(built, S3QuarantineStorageAdapter)
    app = create_app(settings=s3_settings, object_storage=adapter)
    caps = TestClient(app).get("/api/v1/system/capabilities").json()
    assert caps["adapters"]["storage"] == "s3"


# --- 4. Allowlisted HTTP Model Gateway Adapter (FR-06, FR-07, TC-32) ---


def test_http_model_gateway_end_to_end_verification_and_guardrails(
    sqlite_engine,
    seeded_tenants,
) -> None:
    subject = "Air RFQ FRA to ORD 350 kg"
    body = "Need air quote FRA to ORD 350 kg STANDARD 1.5 cbm ready tomorrow."
    start_w = body.index("350 kg")
    end_w = body.index(" kg")

    # Case A: Grounded HTTP extraction passes verifier
    def valid_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer secret-llm-token"
        req_json = json.loads(request.content.decode("utf-8"))
        assert "<<<UNTRUSTED_EMAIL_BODY>>>" in req_json["prompt"]
        email_uuid = req_json["email_id"]
        return httpx.Response(
            200,
            json={
                "usage": {"input_tokens": 120, "output_tokens": 85},
                "proposal": {
                    "classification": "rfq",
                    "classification_reason": "Inbound air RFQ with lane and weight.",
                    "fields": {
                        "mode": {
                            "value": "air",
                            "unit": None,
                            "namespace": None,
                            "state": "extracted",
                            "evidence": [
                                {
                                    "source_type": "email_body",
                                    "source_id": email_uuid,
                                    "start_offset": body.index("air"),
                                    "end_offset": body.index("air") + 3,
                                    "page_number": None,
                                    "quote": "air",
                                }
                            ],
                        },
                        "gross_weight": {
                            "value": "350",
                            "unit": "kg",
                            "namespace": None,
                            "state": "extracted",
                            "evidence": [
                                {
                                    "source_type": "email_body",
                                    "source_id": email_uuid,
                                    "start_offset": start_w,
                                    "end_offset": start_w + 3,
                                    "page_number": None,
                                    "quote": "350",
                                }
                            ],
                        },
                    },
                },
            },
        )

    http_settings = Settings(
        app_env="test",
        model_gateway_mode="http",
        model_gateway_url="https://llm.example.invalid/v1/extract",
        model_gateway_allowed_hosts=["llm.example.invalid"],
        model_gateway_api_key=SecretStr("secret-llm-token"),
    )
    gw = HttpModelGatewayAdapter(
        http_settings, http_client=httpx.Client(transport=httpx.MockTransport(valid_handler))
    )

    with build_session_factory(sqlite_engine)() as db_session:
        raw_obj1 = StoredObject(
            tenant_id=seeded_tenants.tenant_a_id,
            id=uuid.uuid4(),
            object_key=f"{seeded_tenants.tenant_a_id}/raw-email-1",
            sha256="a" * 64,
            size_bytes=len(body),
            declared_mime="message/rfc822",
            detected_mime="text/plain",
            scan_state="clean",
            retention_deadline=datetime.now(UTC) + timedelta(days=30),
        )
        raw_obj2 = StoredObject(
            tenant_id=seeded_tenants.tenant_a_id,
            id=uuid.uuid4(),
            object_key=f"{seeded_tenants.tenant_a_id}/raw-email-2",
            sha256="b" * 64,
            size_bytes=20,
            declared_mime="message/rfc822",
            detected_mime="text/plain",
            scan_state="clean",
            retention_deadline=datetime.now(UTC) + timedelta(days=30),
        )
        db_session.add_all([raw_obj1, raw_obj2])
        db_session.flush()

        email_obj = Email(
            tenant_id=seeded_tenants.tenant_a_id,
            provider="mock_webhook",
            account_id="acct-test-1",
            provider_event_id=f"http-gw-{uuid.uuid4().hex}",
            message_id=f"msg-{uuid.uuid4().hex}",
            sender="shipper@example.invalid",
            recipient_alias="rfq@acme.example.invalid",
            subject=subject,
            sanitized_text_preview=body,
            raw_object_id=raw_obj1.id,
            classification="unknown",
            scan_state="clean",
            received_at=datetime.now(UTC),
        )
        db_session.add(email_obj)
        db_session.flush()

        extracted = extract_inquiry_from_email(
            db_session,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email_obj.id,
            settings=http_settings,
            gateway=gw,
        )
        assert extracted.classification == "rfq"
        assert extracted.revisions[0].mode == "air"
        assert Decimal(str(extracted.revisions[0].gross_weight)) == Decimal("350")
        assert end_w > start_w

        # Case B: Oversized / error HTTP gateway fails closed without leaking secret
        huge_body = b"{" + b" " * MAX_MODEL_GATEWAY_RESPONSE_BYTES + b"}"
        oversized_gw = HttpModelGatewayAdapter(
            http_settings,
            http_client=httpx.Client(
                transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=huge_body))
            ),
        )
        with pytest.raises(AppProblemError) as exc_info:
            oversized_gw.classify_and_extract_inquiry(
                email_id=uuid.uuid4(), subject=subject, body_text=body
            )
        assert "secret-llm-token" not in str(exc_info.value)

        # Case C: Kill-switch prevents invoking HTTP model gateway altogether
        calls = 0

        def counting_handler(_req: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(500)

        kill_settings = Settings(
            app_env="test",
            model_gateway_mode="http",
            model_gateway_url="https://llm.example.invalid/v1/extract",
            model_gateway_allowed_hosts=["llm.example.invalid"],
            ai_kill_switch_enabled=True,
        )
        email2 = Email(
            tenant_id=seeded_tenants.tenant_a_id,
            provider="mock_webhook",
            account_id="acct-test-1",
            provider_event_id=f"http-ks-{uuid.uuid4().hex}",
            message_id=f"msg-{uuid.uuid4().hex}",
            sender="shipper@example.invalid",
            recipient_alias="rfq@acme.example.invalid",
            subject="Manual fallback check",
            sanitized_text_preview="Needs manual triage",
            raw_object_id=raw_obj2.id,
            classification="unknown",
            scan_state="clean",
            received_at=datetime.now(UTC),
        )
        db_session.add(email2)
        db_session.flush()
        fallback = extract_inquiry_from_email(
            db_session,
            tenant_id=seeded_tenants.tenant_a_id,
            email_id=email2.id,
            settings=kill_settings,
            gateway=HttpModelGatewayAdapter(
                kill_settings,
                http_client=httpx.Client(transport=httpx.MockTransport(counting_handler)),
            ),
        )
        assert calls == 0
        assert fallback.review_required is True
        assert "AI_KILL_SWITCH_ENABLED" in fallback.warnings
