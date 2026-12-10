"""UX inbox triage: linked inquiry, deterministic review reasons and allowlisted filters."""

from __future__ import annotations

from typing import get_args

import pytest
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.database import build_session_factory
from app.inbox.models import Email
from app.inbox.schemas import EmailClassificationFilter, EmailReviewReason
from app.inbox.service import derive_email_review_reasons, summarize_inbox_emails
from app.inquiries.schemas import EmailClassification
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants
from tests.test_m3_inquiries_api import _seed_email_row


def _coordinator_headers(mock_oidc: MockOIDCAdapter, seeded: SeededTenants) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
        display_name="Alpha Coordinator",
        mfa_verified=True,
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(seeded.tenant_a_id)}


@pytest.mark.parametrize(
    ("scan_state", "classification", "inquiry_review_required", "expected"),
    [
        ("clean", "rfq", None, []),
        ("clean", "rfq", False, []),
        ("clean", "rfq", True, ["inquiry_review_required"]),
        ("quarantined", "pending", None, ["scan_pending", "unclassified"]),
        (
            "partial_blocked",
            "unknown",
            True,
            ["attachment_blocked", "unknown_type", "inquiry_review_required"],
        ),
        ("registered", "other", None, ["scan_pending"]),
    ],
)
def test_review_reasons_are_deterministic_codes(
    scan_state: str,
    classification: str,
    inquiry_review_required: bool | None,
    expected: list[str],
) -> None:
    reasons = derive_email_review_reasons(
        scan_state=scan_state,
        classification=classification,
        inquiry_review_required=inquiry_review_required,
    )
    assert reasons == expected
    assert set(reasons) <= set(get_args(EmailReviewReason))


def test_classification_filter_stays_in_sync_with_enum() -> None:
    assert set(get_args(EmailClassificationFilter)) == {c.value for c in EmailClassification} | {
        "pending"
    }


def test_inbox_list_links_inquiry_and_clears_review_reason_after_confirmation(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coordinator_headers(mock_oidc, seeded_tenants)
    rfq_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ Air FRA to ORD",
        body="Need air freight quote from FRA to ORD.\nCargo: Microchips\n450 kg, FCA.",
    )
    blocked_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Docs with blocked attachment",
        body="See attached.",
        scan_state="partial_blocked",
    )

    before = client.get("/api/v1/emails", headers=headers)
    assert before.status_code == 200
    rows = {item["id"]: item for item in before.json()["items"]}
    assert rows[str(rfq_id)]["linked_inquiry_id"] is None
    assert rows[str(rfq_id)]["review_reasons"] == ["unclassified"]
    assert rows[str(blocked_id)]["review_reasons"] == ["attachment_blocked", "unclassified"]

    extracted = client.post(f"/api/v1/emails/{rfq_id}/extract", headers=headers)
    assert extracted.status_code == 201
    inquiry = extracted.json()

    after_extract = client.get("/api/v1/emails", headers=headers).json()["items"]
    linked = next(item for item in after_extract if item["id"] == str(rfq_id))
    assert linked["linked_inquiry_id"] == inquiry["id"]
    assert linked["classification"] == inquiry["classification"]
    assert "inquiry_review_required" in linked["review_reasons"]

    confirmed = client.post(
        f"/api/v1/inquiries/{inquiry['id']}/confirm",
        headers=headers,
        json={"revision": inquiry["current_revision"], "expected_version": inquiry["version"]},
    )
    assert confirmed.status_code == 200
    after_confirm = client.get("/api/v1/emails", headers=headers).json()["items"]
    row = next(item for item in after_confirm if item["id"] == str(rfq_id))
    assert ("inquiry_review_required" in row["review_reasons"]) is confirmed.json()[
        "review_required"
    ]


def test_inbox_filters_are_allowlisted_and_combine_with_tenant_scope(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coordinator_headers(mock_oidc, seeded_tenants)
    clean_id = _seed_email_row(
        sqlite_engine, tenant_id=seeded_tenants.tenant_a_id, subject="Clean", body="Hello"
    )
    blocked_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="Blocked",
        body="Hello",
        scan_state="partial_blocked",
    )
    _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_b_id,
        subject="Other tenant blocked",
        body="Hello",
        scan_state="partial_blocked",
    )

    blocked = client.get("/api/v1/emails?scan_state=partial_blocked", headers=headers)
    assert blocked.status_code == 200
    assert [item["id"] for item in blocked.json()["items"]] == [str(blocked_id)]

    pending = client.get("/api/v1/emails?classification=pending&scan_state=clean", headers=headers)
    assert pending.status_code == 200
    assert [item["id"] for item in pending.json()["items"]] == [str(clean_id)]

    assert client.get("/api/v1/emails?classification=rfq", headers=headers).json()["items"] == []

    for bad in ("scan_state=infected", "classification=DROP%20TABLE", "scan_state="):
        rejected = client.get(f"/api/v1/emails?{bad}", headers=headers)
        assert rejected.status_code == 422, bad
        assert rejected.headers["content-type"].startswith("application/problem+json")


def test_inquiry_link_lookup_is_bound_to_the_requesting_tenant(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coordinator_headers(mock_oidc, seeded_tenants)
    email_id = _seed_email_row(
        sqlite_engine,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="RFQ Air FRA to ORD",
        body="Need air freight quote from FRA to ORD.\nCargo: Microchips\n450 kg, FCA.",
    )
    assert client.post(f"/api/v1/emails/{email_id}/extract", headers=headers).status_code == 201

    with build_session_factory(sqlite_engine)() as db:
        email = db.scalars(select(Email).where(Email.id == email_id)).one()
        own = summarize_inbox_emails(db, tenant_id=seeded_tenants.tenant_a_id, emails=[email])
        foreign = summarize_inbox_emails(db, tenant_id=seeded_tenants.tenant_b_id, emails=[email])
        empty = summarize_inbox_emails(db, tenant_id=seeded_tenants.tenant_a_id, emails=[])
    assert own[0].linked_inquiry_id is not None
    assert foreign[0].linked_inquiry_id is None
    assert empty == []


def test_inbox_pages_are_complete_and_cursors_are_bound_to_filters(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> None:
    headers = _coordinator_headers(mock_oidc, seeded_tenants)

    def seed(subject: str, scan_state: str) -> str:
        return str(
            _seed_email_row(
                sqlite_engine,
                tenant_id=seeded_tenants.tenant_a_id,
                subject=subject,
                body="Hello",
                scan_state=scan_state,
            )
        )

    clean = {seed(f"Clean {n}", "clean") for n in range(5)}
    blocked = {seed(f"Blocked {n}", "partial_blocked") for n in range(2)}

    def get(params: dict[str, str]) -> tuple[int, dict]:  # type: ignore[type-arg]
        res = client.get("/api/v1/emails", headers=headers, params=params)
        return res.status_code, res.json()

    # Filtered and unfiltered walks each return every matching message exactly once.
    for filters, expected in (({"scan_state": "clean"}, clean), ({}, clean | blocked)):
        seen: list[str] = []
        params = {**filters, "limit": "2"}
        for _ in range(10):
            code, page = get(params)
            assert code == 200
            seen += [item["id"] for item in page["items"]]
            assert page["has_more"] is (page["next_cursor"] is not None)
            if page["next_cursor"] is None:
                break
            params = {**filters, "limit": "2", "cursor": page["next_cursor"]}
        assert len(seen) == len(expected)
        assert set(seen) == expected

    # A cursor issued under one filter set is rejected under any other.
    filtered = get({"scan_state": "clean", "limit": "2"})[1]["next_cursor"]
    unfiltered = get({"limit": "2"})[1]["next_cursor"]
    for params in (
        {"cursor": filtered},
        {"cursor": filtered, "scan_state": "partial_blocked"},
        {"cursor": filtered, "scan_state": "clean", "classification": "pending"},
        {"cursor": unfiltered, "scan_state": "clean"},
    ):
        code, problem = get(params)
        assert code == 400, params
        assert problem["code"] == "INVALID_CURSOR"
