"""FR-04 / NFR-10 (TC-04, TC-21): identical requests sent at the same moment act as one."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_engine, build_session_factory, set_tenant_rls_context
from app.inbox.models import Email
from app.inbox.service import sign_webhook_body
from app.inquiries.models import Inquiry
from app.main import create_app
from app.organizations.models import InboundAlias, Invitation, Membership, Organization, User
from app.quotations.models import Quote
from app.rates.models import PricingRule
from app.workflows.models import Job
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

_MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
_APP_URL = os.getenv("TEST_POSTGRES_APP_URL")
_COPIES = 4
_CSV = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref\n"
    "AIR-DUP,CARR-SYNTH,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,5000,USD,3.00,100.00,"
    "2026-01-01,2099-12-31,100,,\n"
)

pytestmark = [
    pytest.mark.postgres_rls,
    pytest.mark.skipif(not (_MIGRATION_URL and _APP_URL), reason="needs a live PostgreSQL 16"),
]


@dataclass
class _Workspace:
    client: TestClient
    engine: Engine
    settings: Settings
    tenant_id: uuid.UUID
    headers: dict[str, dict[str, str]]

    def count(self, model: Any) -> int:
        with build_session_factory(self.engine)() as db:
            set_tenant_rls_context(db, self.tenant_id)
            return db.scalar(select(func.count()).select_from(model)) or 0


@pytest.fixture
def workspace(test_settings: Settings) -> Iterator[_Workspace]:
    """A new tenant on live PostgreSQL, used through the API as the runtime role."""
    assert _MIGRATION_URL is not None and _APP_URL is not None
    subprocess.run(  # noqa: S603 - fixed local command
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "MIGRATION_DATABASE_URL": _MIGRATION_URL, "DATABASE_URL": _APP_URL},
        check=True,
    )
    engine = build_engine(test_settings, url_override=_APP_URL)
    tenant_id = uuid.uuid4()
    oidc = MockOIDCAdapter(test_settings)
    headers: dict[str, dict[str, str]] = {}
    with build_session_factory(engine)() as db:
        set_tenant_rls_context(db, tenant_id)
        db.add(Organization(id=tenant_id, name=f"Duplicates {tenant_id}"))
        db.flush()
        for role in ("tenant_admin", "coordinator", "pricing_officer", "reviewer"):
            subject = f"dup-{role}-{tenant_id}"
            email = f"{role}@{tenant_id}.example.invalid"
            user = User(
                id=uuid.uuid4(),
                issuer=test_settings.oidc_issuer_url,
                subject=subject,
                email=email,
                display_name=role,
            )
            db.add(user)
            db.flush()
            db.add(
                Membership(
                    tenant_id=tenant_id,
                    id=uuid.uuid4(),
                    user_id=user.id,
                    role=role,
                    status="active",
                )
            )
            token = oidc.issue_mock_token(
                subject=subject, email=email, display_name=role, mfa_verified=True
            )
            headers[role] = {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}
        db.commit()
    app = create_app(test_settings, engine=engine)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield _Workspace(client, engine, test_settings, tenant_id, headers)
    engine.dispose()


def _send_together(send: Callable[[int], Response]) -> list[Response]:
    barrier = Barrier(_COPIES)

    def one(copy: int) -> Response:
        barrier.wait(timeout=10)
        return send(copy)

    with ThreadPoolExecutor(_COPIES) as pool:
        return list(pool.map(one, range(_COPIES)))


def test_email_delivered_several_times_at_once_is_stored_once(workspace: _Workspace) -> None:
    alias = f"rfq-{workspace.tenant_id}@acme.example.invalid"
    created = workspace.client.post(
        "/api/v1/inbound-aliases",
        headers=workspace.headers["tenant_admin"],
        json={
            "alias_address": alias,
            "provider": "mock_forwarding",
            "provider_account_binding": "acct-dup",
        },
    )
    assert created.status_code == 201, created.text
    secret = workspace.settings.webhook_signing_secret.get_secret_value()
    # Separate app instances stand in for the several server processes used in hosting.
    with ExitStack() as stack:
        servers = [
            stack.enter_context(
                TestClient(
                    create_app(workspace.settings, engine=workspace.engine),
                    raise_server_exceptions=False,
                )
            )
            for _ in range(_COPIES)
        ]
        _deliver_and_check(workspace, servers, alias=alias, secret=secret)


def _deliver_and_check(
    workspace: _Workspace, servers: list[TestClient], *, alias: str, secret: str
) -> None:
    for number in range(1, 6):
        timestamp = int(time.time())
        raw, signature = sign_webhook_body(
            {
                "provider_event_id": f"evt-{number}",
                "account_id": "acct-dup",
                "message_id": f"<{number}@shipper.example.invalid>",
                "recipient_alias": alias,
                "sender": "buyer@shipper.example.invalid",
                "subject": "Air RFQ",
                "received_at": "2026-12-03T10:05:00Z",
                "text_body": "350 kg FRA to ORD",
            },
            timestamp=timestamp,
            secret=secret,
        )
        responses = _send_together(
            lambda copy, raw=raw, timestamp=timestamp, signature=signature: servers[  # type: ignore[misc]
                copy
            ].post(
                "/api/v1/webhooks/email/mock_forwarding",
                content=raw,
                headers={
                    "X-Webhook-Timestamp": str(timestamp),
                    "X-Webhook-Signature": signature,
                },
            )
        )
        assert [r.status_code for r in responses] == [202] * _COPIES
        assert len({(r.json()["email_id"], r.json()["job_id"]) for r in responses}) == 1
        assert sorted(r.json()["deduplicated"] for r in responses) == [False, True, True, True]
        assert workspace.count(Email) == number
        assert workspace.count(Job) == number
        # A losing copy must not leave a customer's email in storage with no record of it.
        stored = Path(workspace.settings.quarantine_storage_dir).rglob("*")
        assert sum(1 for item in stored if item.is_file()) == number


def test_quote_requested_several_times_at_once_is_created_once(workspace: _Workspace) -> None:
    post = workspace.client.post
    coordinator = workspace.headers["coordinator"]
    version = post(
        "/api/v1/rate-imports",
        headers=workspace.headers["pricing_officer"],
        json={"name": "Duplicates", "csv_content": _CSV},
    ).json()
    published = post(
        f"/api/v1/rate-versions/{version['id']}/publish",
        headers=workspace.headers["reviewer"],
        json={"expected_version": 1},
    )
    assert published.status_code == 200, published.text
    inquiry = post(
        "/api/v1/inquiries",
        headers=coordinator,
        json={
            "mode": "air",
            "origin_namespace": "IATA",
            "origin_code": "FRA",
            "destination_namespace": "IATA",
            "destination_code": "ORD",
            "gross_weight": "350",
            "weight_unit": "kg",
            "readiness_date": "2026-06-15",
        },
    ).json()
    confirmed = post(
        f"/api/v1/inquiries/{inquiry['id']}/confirm",
        headers=coordinator,
        json={"revision": 1, "expected_version": 1},
    )
    assert confirmed.status_code == 200, confirmed.text

    for number in range(1, 6):
        responses = _send_together(
            lambda _, number=number: post(  # type: ignore[misc]
                "/api/v1/quotes",
                headers={**coordinator, "Idempotency-Key": f"dup-{number}"},
                json={
                    "inquiry_id": inquiry["id"],
                    "inquiry_revision": 1,
                    "rate_version_id": version["id"],
                    "currency": "USD",
                    "allow_clarification_draft": True,
                },
            )
        )
        assert [r.status_code for r in responses] == [201] * _COPIES, responses[0].text
        assert len({r.json()["id"] for r in responses}) == 1
        assert workspace.count(Quote) == number


def test_pricing_rule_saved_several_times_at_once_is_stored_once(workspace: _Workspace) -> None:
    for number in range(1, 6):
        responses = _send_together(
            lambda _, number=number: workspace.client.post(  # type: ignore[misc]
                "/api/v1/pricing-rules",
                headers=workspace.headers["pricing_officer"],
                json={
                    "rule_ref": f"VOL_{number}",
                    "rule_kind": "volumetric",
                    "config_json": {"divisor_cm3_per_kg": "6000", "require_volume": True},
                },
            )
        )
        assert sorted(r.status_code for r in responses) == [201, 409, 409, 409]
        refused = {r.json()["code"] for r in responses if r.status_code == 409}
        assert refused == {"PRICING_RULE_EXISTS"}
        assert workspace.count(PricingRule) == number


def test_admin_actions_sent_several_times_at_once_happen_once(workspace: _Workspace) -> None:
    admin = workspace.headers["tenant_admin"]
    requests: list[tuple[str, dict[str, str], Any]] = [
        (
            "/api/v1/memberships/invitations",
            {"email": f"new@{workspace.tenant_id}.example.invalid", "role": "coordinator"},
            Invitation,
        ),
        (
            "/api/v1/inbound-aliases",
            {
                "alias_address": f"ops-{workspace.tenant_id}@acme.example.invalid",
                "provider": "mock_forwarding",
                "provider_account_binding": "acct-dup",
            },
            InboundAlias,
        ),
    ]
    for path, body, model in requests:
        responses = _send_together(
            lambda _, path=path, body=body: workspace.client.post(  # type: ignore[misc]
                path, headers={**admin, "Idempotency-Key": "dup-admin"}, json=body
            )
        )
        assert [r.status_code for r in responses] == [201] * _COPIES, path
        assert len({r.json()["id"] for r in responses}) == 1
        assert workspace.count(model) == 1


def test_create_sent_several_times_with_one_key_creates_once(workspace: _Workspace) -> None:
    body = {
        "mode": "ocean",
        "origin_code": "CNSHA",
        "origin_namespace": "UNLOCODE",
        "destination_code": "USLAX",
        "destination_namespace": "UNLOCODE",
        "gross_weight": "1200",
        "weight_unit": "kg",
    }
    for number in range(1, 4):
        headers = {**workspace.headers["coordinator"], "Idempotency-Key": f"dup-create-{number}"}
        responses = _send_together(
            lambda _, headers=headers: workspace.client.post(  # type: ignore[misc]
                "/api/v1/inquiries", headers=headers, json=body
            )
        )
        assert [r.status_code for r in responses] == [201] * _COPIES, [r.text for r in responses]
        assert len({r.json()["id"] for r in responses}) == 1
        assert workspace.count(Inquiry) == number
