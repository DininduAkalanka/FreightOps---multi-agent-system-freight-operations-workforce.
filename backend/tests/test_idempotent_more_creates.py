"""SEC-05 / api-contract: rate import, deletion request, guidance and invoice-check creates.

Retried with one Idempotency-Key, each acts once: one record, the same ID back, only that ID
kept for the key, and the same key with another body refused.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.idempotency import IdempotencyRecord
from app.finance.models import InvoiceReconciliation
from app.knowledge.models import KnowledgeDocument
from app.privacy.models import DeletionRequest
from app.rates.models import RateVersion
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.conftest import SeededTenants
from tests.test_m4_quotes_api import _create_member
from tests.test_p1_knowledge_rag import _rag_client
from tests.test_p2_invoice_reconciliation import _approve_1500_quote, _finance_client

_CSV = (
    "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,"
    "destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,"
    "effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref\n"
    "AIR-RETRY,CARR-SYNTH,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,5000,USD,3.00,100.00,"
    "2026-01-01,2099-12-31,100,,\n"
)


def _token_headers(
    mock_oidc: MockOIDCAdapter, tenant_id: uuid.UUID, *, subject: str, email: str
) -> dict[str, str]:
    token = mock_oidc.issue_mock_token(
        subject=subject, email=email, display_name=subject, mfa_verified=True
    )
    return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}


def _count(engine: Engine, model: Any) -> int:
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def _check_retry_acts_once(
    client: TestClient,
    engine: Engine,
    *,
    path: str,
    headers: dict[str, str],
    body: dict[str, Any],
    changed: dict[str, Any],
    model: Any,
) -> None:
    before = _count(engine, model)
    keyed = {**headers, "Idempotency-Key": f"once-{model.__tablename__}"}
    first = client.post(path, headers=keyed, json=body)
    again = client.post(path, headers=keyed, json=body)
    assert first.status_code == 201, first.text
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert _count(engine, model) == before + 1
    with Session(engine) as db:
        kept = db.scalar(
            select(IdempotencyRecord.response_body).where(
                IdempotencyRecord.idempotency_key == keyed["Idempotency-Key"]
            )
        )
    assert kept == {"id": first.json()["id"]}
    conflict = client.post(path, headers=keyed, json=changed)
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["code"] == "IDEMPOTENCY_CONFLICT"
    assert _count(engine, model) == before + 1


def test_rate_import_retry_acts_once(
    client: TestClient,
    test_settings: Settings,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    _create_member(
        sqlite_engine,
        test_settings,
        tenant_id=seeded_tenants.tenant_a_id,
        subject="sub-pricing-idem",
        email="pricing.idem@alpha.example.invalid",
        role="pricing_officer",
    )
    headers = _token_headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-pricing-idem",
        email="pricing.idem@alpha.example.invalid",
    )
    body = {"name": "Retry Air Tariff", "csv_content": _CSV}
    _check_retry_acts_once(
        client,
        sqlite_engine,
        path="/api/v1/rate-imports",
        headers=headers,
        body=body,
        changed={**body, "name": "Another Tariff"},
        model=RateVersion,
    )


def test_deletion_request_retry_acts_once(
    client: TestClient,
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
) -> None:
    tenant = seeded_tenants.tenant_a_id
    coord = _token_headers(
        mock_oidc, tenant, subject="sub-coord-a", email="coord@alpha.example.invalid"
    )
    customer = client.post(
        "/api/v1/customers",
        headers=coord,
        json={
            "name": "Leaving Shipper",
            "external_ref": "LEAVING-1",
            "contact_email": "leaving@shipper.example.invalid",
        },
    )
    assert customer.status_code == 201, customer.text
    admin = _token_headers(
        mock_oidc, tenant, subject="sub-admin-a", email="admin@alpha.example.invalid"
    )
    body = {
        "subject_type": "customer",
        "subject_id": customer.json()["id"],
        "legal_basis": "Customer asked for erasure",
    }
    _check_retry_acts_once(
        client,
        sqlite_engine,
        path="/api/v1/deletion-requests",
        headers=admin,
        body=body,
        changed={**body, "legal_basis": "Another basis"},
        model=DeletionRequest,
    )


def test_guidance_document_retry_acts_once(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    rag_client = _rag_client(sqlite_engine, tmp_path, enable_knowledge_rag=True)
    headers = _token_headers(
        mock_oidc,
        seeded_tenants.tenant_a_id,
        subject="sub-coord-a",
        email="coord@alpha.example.invalid",
    )
    body = {
        "title": "Retry Packaging SOP",
        "doc_category": "sop",
        "acl_roles": ["coordinator"],
        "content": "# Packaging\nUse approved packaging for every synthetic shipment.",
    }
    _check_retry_acts_once(
        rag_client,
        sqlite_engine,
        path="/api/v1/knowledge/documents",
        headers=headers,
        body=body,
        changed={**body, "title": "Another SOP"},
        model=KnowledgeDocument,
    )


def test_invoice_check_retry_acts_once(
    sqlite_engine: Engine,
    mock_oidc: MockOIDCAdapter,
    seeded_tenants: SeededTenants,
    tmp_path: object,
) -> None:
    fin_client = _finance_client(sqlite_engine, tmp_path, enable_invoice_reconciliation=True)
    ctx_data = _approve_1500_quote(sqlite_engine, fin_client, mock_oidc, seeded_tenants)
    headers = {
        "Authorization": f"Bearer {ctx_data['mgr_token']}",
        "X-Tenant-ID": str(seeded_tenants.tenant_a_id),
    }
    body = {
        "quote_id": ctx_data["quote_id"],
        "invoice_number": "INV-RETRY-1",
        "vendor_name": "EuroAir Synthetic",
        "invoice_currency": "USD",
        "invoice_total": "1580.00",
        "tolerance_amount": "0.00",
        "invoice_lines": [
            {"charge_code": "FREIGHT_BASE", "amount": "1250.00"},
            {"charge_code": "HANDLING", "amount": "200.00"},
            {"charge_code": "FIXED_FUEL", "amount": "130.00"},
        ],
    }
    _check_retry_acts_once(
        fin_client,
        sqlite_engine,
        path="/api/v1/finance/reconciliations",
        headers=headers,
        body=body,
        changed={**body, "invoice_number": "INV-RETRY-2"},
        model=InvoiceReconciliation,
    )
