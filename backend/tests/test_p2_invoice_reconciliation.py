"""FR-27 / TC-26: P2 Decimal invoice reconciliation variance engine & no-payment tests."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.documents.models import Document, StoredObject
from app.main import create_app
from app.quotations.models import QuoteLine, QuoteRevision
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants
from tests.test_m5_approvals_and_export import _bootstrap_firm_quote


def _finance_client(
    sqlite_engine: Engine,
    tmp_path: object,
    *,
    enable_invoice_reconciliation: bool = True,
) -> TestClient:
    cfg = Settings(
        app_env="test",
        oidc_mode="mock",
        model_gateway_mode="mock",
        allow_synthetic_seed=False,
        enable_invoice_reconciliation=enable_invoice_reconciliation,
        database_url="sqlite+pysqlite:///:memory:",
        quarantine_storage_dir=str(tmp_path),
    )
    app = create_app(settings=cfg, engine=sqlite_engine)
    return TestClient(app)


def _approve_1500_quote(
    sqlite_engine: Engine,
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> dict[str, Any]:
    test_settings = Settings(app_env="test", enable_invoice_reconciliation=True)
    ctx_data = _bootstrap_firm_quote(
        client, test_settings, mock_oidc, sqlite_engine, seeded_tenants
    )
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}

    # Normalize revision 1 lines cleanly to sum to exactly 1500.00 USD (TC-26 golden fixture).
    session_factory = build_session_factory(sqlite_engine)
    with session_factory() as db:
        q_rev = db.scalar(
            select(QuoteRevision).where(QuoteRevision.quote_id == uuid.UUID(ctx_data["quote_id"]))
        )
        assert q_rev is not None
        lines = list(
            db.scalars(
                select(QuoteLine)
                .where(QuoteLine.quote_revision_id == q_rev.id)
                .order_by(QuoteLine.line_order.asc())
            ).all()
        )
        for idx, ln in enumerate(lines):
            if idx == 0:
                ln.charge_code = "FREIGHT_BASE"
                ln.amount = Decimal("1200.00")
            elif idx == 1:
                ln.charge_code = "HANDLING"
                ln.amount = Decimal("200.00")
            elif idx == 2:
                ln.charge_code = "FIXED_FUEL"
                ln.amount = Decimal("100.00")
            else:
                ln.amount = Decimal("0.00")
        q_rev.subtotal = Decimal("1500.00")
        q_rev.total = Decimal("1500.00")
        db.commit()

    sub = client.post(
        f"/api/v1/quotes/{ctx_data['quote_id']}/submit",
        headers=h_mgr,
        json={
            "revision": 1,
            "expected_version": 1,
            "expected_payload_hash": ctx_data["payload_hash"],
        },
    )
    assert sub.status_code == 201
    app_id = sub.json()["id"]
    dec = client.post(
        f"/api/v1/approvals/{app_id}/decision",
        headers=h_rev,
        json={
            "decision": "approved",
            "reason": "Approve 1500.00 USD baseline for TC-26",
            "expected_payload_hash": ctx_data["payload_hash"],
            "expected_version": 1,
        },
    )
    assert dec.status_code == 200
    return ctx_data


def test_finance_reconciliation_fails_closed_when_disabled(
    client: TestClient,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    caps = client.get("/api/v1/system/capabilities").json()
    assert caps["p2_capabilities"]["invoice_reconciliation"] is False

    admin_tok = mock_oidc.issue_mock_token(
        subject="sub-admin-a",
        email="admin@alpha.example.invalid",
        display_name="Alpha Admin",
        mfa_verified=True,
    )
    res = client.get(
        "/api/v1/finance/reconciliations",
        headers={
            "Authorization": f"Bearer {admin_tok}",
            "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
        },
    )
    assert res.status_code == 503
    assert res.json()["code"] == "FEATURE_DISABLED"


def test_tc26_approved_1500_vs_invoice_1580_variance_80_and_no_payment_action(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    fin_client = _finance_client(sqlite_engine, tmp_path, enable_invoice_reconciliation=True)
    caps = fin_client.get("/api/v1/system/capabilities").json()
    assert caps["phase"] == "P2"
    assert caps["p2_capabilities"]["invoice_reconciliation"] is True

    ctx_data = _approve_1500_quote(sqlite_engine, fin_client, mock_oidc, seeded_tenants)
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}
    h_rev = {"Authorization": f"Bearer {ctx_data['rev_token']}", "X-Tenant-ID": tid}
    h_coord = {"Authorization": f"Bearer {ctx_data['coord_token']}", "X-Tenant-ID": tid}

    # TC-26 exact scenario: Approved 1500.00 USD vs Invoice 1580.00 USD -> +80.00 variance
    rec_res = fin_client.post(
        "/api/v1/finance/reconciliations",
        headers=h_mgr,
        json={
            "quote_id": ctx_data["quote_id"],
            "invoice_number": "INV-TC26-1580",
            "vendor_name": "EuroAir Synthetic",
            "invoice_currency": "USD",
            "invoice_total": "1580.00",
            "tolerance_amount": "0.00",
            "invoice_lines": [
                {"charge_code": "FREIGHT_BASE", "amount": "1250.00"},
                {"charge_code": "HANDLING", "amount": "200.00"},
                {"charge_code": "FIXED_FUEL", "amount": "130.00"},
            ],
        },
    )
    assert rec_res.status_code == 201
    rec = rec_res.json()
    assert rec["approved_quote_total"] == "1500.00"
    assert rec["invoice_total"] == "1580.00"
    assert rec["variance_amount"] == "80.00"
    assert rec["status"] == "variance_flagged"
    assert rec["payment_authorized"] is False
    assert rec["payment_action_permitted"] is False
    assert rec["exception_id"] is not None

    by_code = {item["charge_code"]: item for item in rec["line_mappings"]}
    assert by_code["FREIGHT_BASE"]["variance_amount"] == "50.00"
    assert by_code["FREIGHT_BASE"]["match_status"] == "overbilled"
    assert by_code["HANDLING"]["match_status"] == "matched"
    assert by_code["FIXED_FUEL"]["variance_amount"] == "30.00"

    # Exception queue automatically has the opened variance exception.
    excs = fin_client.get("/api/v1/exceptions", headers=h_coord).json()["items"]
    assert any(e["id"] == rec["exception_id"] and e["kind"] == "invoice_variance" for e in excs)

    # Coordinator & non-MFA reviewer cannot acknowledge; MFA reviewer can without paying.
    assert (
        fin_client.post(
            f"/api/v1/finance/reconciliations/{rec['id']}/acknowledge",
            headers=h_coord,
            json={"review_note": "Coord check", "expected_version": 1},
        ).status_code
        == 403
    )
    ack_res = fin_client.post(
        f"/api/v1/finance/reconciliations/{rec['id']}/acknowledge",
        headers=h_rev,
        json={
            "review_note": "Confirmed overbilling dispute sent to carrier",
            "expected_version": 1,
        },
    )
    assert ack_res.status_code == 200
    assert ack_res.json()["status"] == "acknowledged_no_payment"
    assert ack_res.json()["payment_authorized"] is False

    # Cross-tenant isolation: Tenant B sees 0 records.
    admin_b = mock_oidc.issue_mock_token(
        subject="sub-admin-b",
        email="admin@beta.example.invalid",
        display_name="Beta Admin",
        mfa_verified=True,
    )
    b_list = fin_client.get(
        "/api/v1/finance/reconciliations",
        headers={
            "Authorization": f"Bearer {admin_b}",
            "X-Tenant-ID": str(seeded_tenants.tenant_b_id),
        },
    )
    assert b_list.status_code == 200
    assert b_list.json()["total"] == 0


def test_tc26_currency_mismatch_quarantined_doc_and_unmatched_charge_blocks(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    fin_client = _finance_client(sqlite_engine, tmp_path, enable_invoice_reconciliation=True)
    ctx_data = _approve_1500_quote(sqlite_engine, fin_client, mock_oidc, seeded_tenants)
    tid = str(seeded_tenants.tenant_a_id)
    h_mgr = {"Authorization": f"Bearer {ctx_data['mgr_token']}", "X-Tenant-ID": tid}

    # 1. Currency mismatch blocked without blind FX conversion.
    ccy_res = fin_client.post(
        "/api/v1/finance/reconciliations",
        headers=h_mgr,
        json={
            "quote_id": ctx_data["quote_id"],
            "invoice_number": "INV-EUR-1",
            "vendor_name": "EuroAir Synthetic",
            "invoice_currency": "EUR",
            "invoice_total": "1500.00",
            "invoice_lines": [{"charge_code": "FREIGHT_BASE", "amount": "1500.00"}],
        },
    )
    assert ccy_res.status_code == 201
    assert ccy_res.json()["status"] == "currency_mismatch_blocked"
    assert ccy_res.json()["payment_authorized"] is False

    # 2. Unapproved quarantined document blocked cleanly (BR-08).
    bad_obj_id = uuid.uuid4()
    bad_doc_id = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(
            StoredObject(
                tenant_id=seeded_tenants.tenant_a_id,
                id=bad_obj_id,
                object_key=f"tenants/{seeded_tenants.tenant_a_id}/blocked_invoice.pdf",
                sha256="f" * 64,
                size_bytes=512,
                declared_mime="application/pdf",
                detected_mime="application/x-dosexec",
                scan_state="blocked",
                retention_deadline=datetime.now(tz=UTC) + timedelta(days=30),
            )
        )
        db.flush()
        db.add(
            Document(
                tenant_id=seeded_tenants.tenant_a_id,
                id=bad_doc_id,
                object_id=bad_obj_id,
                filename="blocked_invoice.pdf",
                doc_type="invoice",
                parse_status="blocked",
            )
        )
        db.commit()

    doc_err = fin_client.post(
        "/api/v1/finance/reconciliations",
        headers=h_mgr,
        json={
            "quote_id": ctx_data["quote_id"],
            "document_id": str(bad_doc_id),
            "invoice_number": "INV-BAD-DOC",
            "vendor_name": "EuroAir Synthetic",
            "invoice_currency": "USD",
            "invoice_total": "1500.00",
            "invoice_lines": [{"charge_code": "FREIGHT_BASE", "amount": "1500.00"}],
        },
    )
    assert doc_err.status_code == 422
    assert doc_err.json()["code"] == "QUARANTINE_DOCUMENT_BLOCKED"

    # 3. Unmatched charge code even at same 1500.00 total flags unmatched_lines_blocked.
    unmatched = fin_client.post(
        "/api/v1/finance/reconciliations",
        headers=h_mgr,
        json={
            "quote_id": ctx_data["quote_id"],
            "invoice_number": "INV-UNMATCHED",
            "vendor_name": "EuroAir Synthetic",
            "invoice_currency": "USD",
            "invoice_total": "1500.00",
            "invoice_lines": [
                {"charge_code": "FREIGHT_BASE", "amount": "1400.00"},
                {"charge_code": "MYSTERY_SURCHARGE", "amount": "100.00"},
            ],
        },
    )
    assert unmatched.status_code == 201
    assert unmatched.json()["status"] == "unmatched_lines_blocked"
    assert unmatched.json()["payment_authorized"] is False
