"""TC-02 & SEC-02/03: Live PostgreSQL 16 FORCE ROW LEVEL SECURITY integration tests.

Requires live PostgreSQL 16 with separate owner (migration) and non-owner NOBYPASSRLS
runtime role (`freightops_app`). Executed automatically in CI; skipped locally when
TEST_POSTGRES_MIGRATION_URL / TEST_POSTGRES_APP_URL are not set.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from app.approvals.models import Approval
from app.audit.models import AuditEvent
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.database import (
    build_engine,
    build_session_factory,
    set_inbound_alias_lookup_rls_context,
    set_tenant_rls_context,
)
from app.customers.models import Customer
from app.documents.models import Document, DocumentExtraction, StoredObject
from app.exceptions.models import ExceptionRecord
from app.finance.models import InvoiceReconciliation
from app.inbox.models import Email
from app.inquiries.models import ExtractionRun, FieldEvidence, Inquiry, InquiryRevision
from app.knowledge.embeddings import compute_deterministic_embedding
from app.knowledge.models import KnowledgeChunk, KnowledgeDocument
from app.knowledge.schemas import KnowledgeQueryIn
from app.knowledge.service import query_knowledge_rag
from app.native_mail.models import MailOAuthConnection
from app.organizations.models import InboundAlias, Membership, Organization, User
from app.outbound.models import OutboundEffect
from app.privacy.models import DeletionRequest, DeletionTombstone, PrivacyExport
from app.quotations.models import Quote, QuoteLine, QuoteRevision
from app.rates.models import PricingRule, RateRow, RateVersion
from app.shipments.models import Shipment
from app.tracking.models import TrackingEvent
from app.usage.models import TenantQuota, UsageEvent
from app.workflows.models import Job, OutboxEvent
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

MIGRATION_URL = os.getenv("TEST_POSTGRES_MIGRATION_URL")
APP_URL = os.getenv("TEST_POSTGRES_APP_URL")

pytestmark = [
    pytest.mark.postgres_rls,
    pytest.mark.skipif(
        not (MIGRATION_URL and APP_URL),
        reason="Live PostgreSQL URLs (TEST_POSTGRES_MIGRATION_URL, TEST_POSTGRES_APP_URL) not set",
    ),
]


def test_postgres_non_owner_rls_isolation_and_pool_reuse() -> None:
    assert MIGRATION_URL is not None
    assert APP_URL is not None

    # 1. Run Alembic migrations as separate owner/migration role.
    env = os.environ.copy()
    env["MIGRATION_DATABASE_URL"] = MIGRATION_URL
    env["DATABASE_URL"] = APP_URL
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(Path(__file__).resolve().parents[1]),
        check=True,
        env=env,
    )

    owner_settings = Settings(app_env="test", database_url=MIGRATION_URL)
    app_settings = Settings(app_env="test", database_url=APP_URL)

    owner_engine = build_engine(owner_settings)
    # Single-connection pool using production build_engine hooks to test pool reuse (TC-02).
    app_engine = build_engine(app_settings, pool_size=1, max_overflow=0)

    try:
        app_session_factory = build_session_factory(app_engine)
        owner_session_factory = build_session_factory(owner_engine)

        # 2. Verify runtime role lacks superuser and BYPASSRLS (SEC-03).
        with app_session_factory() as db:
            role_row = db.execute(
                text(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
                )
            ).one()
            assert role_row.rolsuper is False
            assert role_row.rolbypassrls is False

        # 3. Seed two tenants via owner connection.
        tenant_a = uuid.uuid4()
        tenant_b = uuid.uuid4()
        user_a = uuid.uuid4()
        user_b = uuid.uuid4()
        with owner_session_factory() as owner_db:
            owner_db.add_all(
                [
                    Organization(id=tenant_a, name="PG Tenant A"),
                    Organization(id=tenant_b, name="PG Tenant B"),
                    User(
                        id=user_a,
                        issuer="https://mock-oidc.example.invalid",
                        subject=f"pg-a-{user_a}",
                        email=f"a-{user_a}@example.invalid",
                        display_name="PG User A",
                    ),
                    User(
                        id=user_b,
                        issuer="https://mock-oidc.example.invalid",
                        subject=f"pg-b-{user_b}",
                        email=f"b-{user_b}@example.invalid",
                        display_name="PG User B",
                    ),
                ]
            )
            owner_db.flush()

            set_tenant_rls_context(owner_db, tenant_a)
            owner_db.add_all(
                [
                    Membership(
                        tenant_id=tenant_a, id=uuid.uuid4(), user_id=user_a, role="tenant_admin"
                    ),
                    InboundAlias(
                        tenant_id=tenant_a,
                        id=uuid.uuid4(),
                        alias_address=f"a-{tenant_a}@example.invalid",
                        provider="mock_forwarding",
                        provider_account_binding="acct-a",
                    ),
                    AuditEvent(
                        tenant_id=tenant_a,
                        id=uuid.uuid4(),
                        actor_kind="system",
                        actor_id="seed",
                        action="seed.a",
                        resource_type="org",
                        resource_id=str(tenant_a),
                        correlation_id="pg-rls-test",
                        policy_result="allowed",
                        redacted_delta={},
                    ),
                    Inquiry(
                        tenant_id=tenant_a,
                        id=uuid.uuid4(),
                        status="needs_review",
                        classification="rfq",
                        classification_reason="seed a",
                    ),
                ]
            )
            owner_db.flush()

            set_tenant_rls_context(owner_db, tenant_b)
            owner_db.add_all(
                [
                    Membership(
                        tenant_id=tenant_b, id=uuid.uuid4(), user_id=user_b, role="tenant_admin"
                    ),
                    InboundAlias(
                        tenant_id=tenant_b,
                        id=uuid.uuid4(),
                        alias_address=f"b-{tenant_b}@example.invalid",
                        provider="mock_forwarding",
                        provider_account_binding="acct-b",
                    ),
                    Inquiry(
                        tenant_id=tenant_b,
                        id=uuid.uuid4(),
                        status="needs_review",
                        classification="rfq",
                        classification_reason="seed b",
                    ),
                ]
            )
            owner_db.commit()

        # 4. Absent tenant context returns 0 rows on all FORCE RLS tables (M1..M4).
        with app_session_factory() as db:
            assert db.scalars(select(InboundAlias)).all() == []
            assert db.scalars(select(Membership)).all() == []
            assert db.scalars(select(AuditEvent)).all() == []
            assert db.scalars(select(StoredObject)).all() == []
            assert db.scalars(select(Email)).all() == []
            assert db.scalars(select(Document)).all() == []
            assert db.scalars(select(Job)).all() == []
            assert db.scalars(select(OutboxEvent)).all() == []
            assert db.scalars(select(ExtractionRun)).all() == []
            assert db.scalars(select(Inquiry)).all() == []
            assert db.scalars(select(InquiryRevision)).all() == []
            assert db.scalars(select(FieldEvidence)).all() == []
            assert db.scalars(select(PricingRule)).all() == []
            assert db.scalars(select(RateVersion)).all() == []
            assert db.scalars(select(RateRow)).all() == []
            assert db.scalars(select(Quote)).all() == []
            assert db.scalars(select(QuoteRevision)).all() == []
            assert db.scalars(select(QuoteLine)).all() == []
            assert db.scalars(select(Approval)).all() == []
            assert db.scalars(select(Customer)).all() == []
            assert db.scalars(select(Shipment)).all() == []
            assert db.scalars(select(DocumentExtraction)).all() == []
            assert db.scalars(select(ExceptionRecord)).all() == []
            assert db.scalars(select(TenantQuota)).all() == []
            assert db.scalars(select(UsageEvent)).all() == []
            assert db.scalars(select(PrivacyExport)).all() == []
            assert db.scalars(select(DeletionRequest)).all() == []
            assert db.scalars(select(DeletionTombstone)).all() == []
            assert db.scalars(select(KnowledgeDocument)).all() == []
            assert db.scalars(select(KnowledgeChunk)).all() == []
            assert db.scalars(select(OutboundEffect)).all() == []
            assert db.scalars(select(MailOAuthConnection)).all() == []
            assert db.scalars(select(TrackingEvent)).all() == []
            assert db.scalars(select(InvoiceReconciliation)).all() == []

        # 5. Tenant A context (even if set session-level) must not leak across pool reuse.
        with app_session_factory() as db:
            db.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, false)"),
                {"tid": str(tenant_a)},
            )
            assert {inq.tenant_id for inq in db.scalars(select(Inquiry)).all()} == {tenant_a}
            aliases_a = db.scalars(select(InboundAlias)).all()
            assert len(aliases_a) == 1
            assert aliases_a[0].tenant_id == tenant_a
            db.commit()

        # Reused connection without setting tenant context must return 0 rows!
        with app_session_factory() as db:
            assert db.scalars(select(InboundAlias)).all() == []
            assert db.scalars(select(Inquiry)).all() == []

        # Scoped webhook lookup reveals only the matching enabled alias, never other tenants.
        with app_session_factory() as db:
            set_inbound_alias_lookup_rls_context(
                db,
                alias_address=f"a-{tenant_a}@example.invalid",
                provider="mock_forwarding",
                account_id="acct-a",
            )
            matched = db.scalars(select(InboundAlias)).all()
            assert len(matched) == 1
            assert matched[0].tenant_id == tenant_a
            db.commit()

        # Tenant B context returns ONLY Tenant B rows, and survives db.commit() on same Session.
        with app_session_factory() as db:
            set_tenant_rls_context(db, tenant_b)
            aliases_b = db.scalars(select(InboundAlias)).all()
            assert len(aliases_b) == 1
            assert aliases_b[0].tenant_id == tenant_b
            assert {inq.tenant_id for inq in db.scalars(select(Inquiry)).all()} == {tenant_b}
            db.commit()
            assert {inq.tenant_id for inq in db.scalars(select(Inquiry)).all()} == {tenant_b}

            # 6. Verify audit_events and privacy/tombstone tables are append-only for runtime role,
            #    and runtime role cannot execute DDL/migrations (SEC-03, TC-19, TC-20, TC-33).
            with pytest.raises(ProgrammingError):
                db.execute(text("DELETE FROM audit_events"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("UPDATE audit_events SET action = 'tampered'"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("DELETE FROM deletion_tombstones"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("DELETE FROM outbound_effects"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("DELETE FROM tracking_events"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("DELETE FROM invoice_reconciliations"))
                db.commit()
            db.rollback()
            with pytest.raises(ProgrammingError):
                db.execute(text("CREATE TABLE unauthorized_runtime_ddl (id int)"))
                db.commit()
            db.rollback()

        # 7. Verify live PG16 pgvector HNSW + ACL-before-ranking + FORCE RLS under non-owner role.
        rag_settings = Settings(app_env="test", enable_knowledge_rag=True, database_url=APP_URL)
        doc_a_id = uuid.uuid4()
        doc_b_id = uuid.uuid4()
        with owner_session_factory() as owner_db:
            set_tenant_rls_context(owner_db, tenant_a)
            owner_db.add(
                KnowledgeDocument(
                    tenant_id=tenant_a,
                    id=doc_a_id,
                    title="PG16 Cold Chain SOP",
                    doc_category="sop",
                    status="approved",
                    acl_roles_json=["tenant_admin", "coordinator"],
                    doc_version=1,
                    source_sha256="a" * 64,
                    created_by_user_id=user_a,
                    approved_by_user_id=user_b,
                )
            )
            owner_db.flush()
            owner_db.add(
                KnowledgeChunk(
                    tenant_id=tenant_a,
                    id=uuid.uuid4(),
                    document_id=doc_a_id,
                    doc_version=1,
                    page_number=1,
                    chunk_index=0,
                    section_heading="Cold Chain",
                    content="Reefer cargo pharma pre-cool SOP requires 2C calibration log.",
                    content_sha256="b" * 64,
                    acl_roles_json=["tenant_admin", "coordinator"],
                    status="active",
                    embedding=compute_deterministic_embedding(
                        "PG16 Cold Chain SOP Cold Chain Reefer cargo pharma pre-cool SOP "
                        "requires 2C calibration log."
                    ),
                )
            )
            owner_db.commit()

            set_tenant_rls_context(owner_db, tenant_b)
            owner_db.add(
                KnowledgeDocument(
                    tenant_id=tenant_b,
                    id=doc_b_id,
                    title="PG16 Tenant B Restricted Policy",
                    doc_category="policy",
                    status="approved",
                    acl_roles_json=["pricing_officer"],
                    doc_version=1,
                    source_sha256="c" * 64,
                    created_by_user_id=user_b,
                    approved_by_user_id=user_a,
                )
            )
            owner_db.flush()
            owner_db.add(
                KnowledgeChunk(
                    tenant_id=tenant_b,
                    id=uuid.uuid4(),
                    document_id=doc_b_id,
                    doc_version=1,
                    page_number=1,
                    chunk_index=0,
                    section_heading="Restricted",
                    content="Tenant B pricing margin secret override 2C pharma.",
                    content_sha256="d" * 64,
                    acl_roles_json=["pricing_officer"],
                    status="active",
                    embedding=compute_deterministic_embedding(
                        "PG16 Tenant B Restricted Policy Tenant B pricing margin secret "
                        "override 2C pharma."
                    ),
                )
            )
            owner_db.commit()

        with app_session_factory() as db:
            set_tenant_rls_context(db, tenant_a)
            org_a = db.scalar(select(Organization).where(Organization.id == tenant_a))
            usr_a = db.scalar(select(User).where(User.id == user_a))
            mem_a = db.scalar(select(Membership).where(Membership.tenant_id == tenant_a))
            assert org_a is not None and usr_a is not None and mem_a is not None
            ctx_a = TenantContext(
                tenant_id=tenant_a,
                organization=org_a,
                user=usr_a,
                membership=mem_a,
                mfa_verified=True,
            )
            ans_a = query_knowledge_rag(
                db,
                settings=rag_settings,
                ctx=ctx_a,
                payload=KnowledgeQueryIn(query="What does the reefer pharma pre-cool SOP require?"),
            )
            assert ans_a.abstained is False
            assert ans_a.retrieval_mode == "pgvector_acl_prefiltered"
            assert len(ans_a.citations) == 1
            assert ans_a.citations[0].document_id == doc_a_id

        with app_session_factory() as db:
            set_tenant_rls_context(db, tenant_b)
            org_b = db.scalar(select(Organization).where(Organization.id == tenant_b))
            usr_b = db.scalar(select(User).where(User.id == user_b))
            mem_b = db.scalar(select(Membership).where(Membership.tenant_id == tenant_b))
            assert org_b is not None and usr_b is not None and mem_b is not None
            ctx_b = TenantContext(
                tenant_id=tenant_b,
                organization=org_b,
                user=usr_b,
                membership=mem_b,
                mfa_verified=True,
            )
            # Tenant B tenant_admin cannot retrieve Tenant A doc (RLS) OR pricing_officer doc (ACL).
            ans_b = query_knowledge_rag(
                db,
                settings=rag_settings,
                ctx=ctx_b,
                payload=KnowledgeQueryIn(query="What does the reefer pharma pre-cool SOP require?"),
            )
            assert ans_b.abstained is True
            assert ans_b.citations == []
    finally:
        app_engine.dispose()
        owner_engine.dispose()
