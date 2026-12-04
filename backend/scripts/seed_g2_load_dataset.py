"""Idempotent synthetic tenant, E2E persona, and 10k-scale shipment seeder (local/test ONLY)."""

from __future__ import annotations

import argparse
import hashlib
import secrets
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app import main as _all_models  # noqa: E402, F401
from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import (  # noqa: E402
    build_engine,
    build_session_factory,
    set_tenant_rls_context,
)
from app.customers.models import Customer  # noqa: E402
from app.documents.models import StoredObject  # noqa: E402
from app.inbox.models import Email  # noqa: E402
from app.inquiries.service import extract_inquiry_from_email  # noqa: E402
from app.organizations.models import InboundAlias, Membership, Organization, User  # noqa: E402
from app.rates.models import PricingRule  # noqa: E402
from app.shipments.models import Shipment  # noqa: E402

ACME_TENANT_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
BETA_TENANT_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

DEMO_PERSONAS: tuple[dict[str, str], ...] = (
    {
        "subject": "demo-coord",
        "email": "coord@acme.example.invalid",
        "display_name": "Acme Coordinator",
        "role": "coordinator",
        "tenant": "acme",
    },
    {
        "subject": "demo-pricing",
        "email": "pricing@acme.example.invalid",
        "display_name": "Acme Pricing",
        "role": "pricing_officer",
        "tenant": "acme",
    },
    {
        "subject": "demo-reviewer",
        "email": "reviewer@acme.example.invalid",
        "display_name": "Acme Reviewer",
        "role": "reviewer",
        "tenant": "acme",
    },
    {
        "subject": "demo-admin",
        "email": "admin@acme.example.invalid",
        "display_name": "Acme Admin",
        "role": "tenant_admin",
        "tenant": "acme",
    },
    {
        "subject": "demo-admin-b",
        "email": "admin@beta.example.invalid",
        "display_name": "Beta Admin",
        "role": "tenant_admin",
        "tenant": "beta",
    },
)


def _get_or_create_org(db: Session, org_id: uuid.UUID, name: str) -> Organization:
    existing = db.scalar(select(Organization).where(Organization.id == org_id))
    if existing is not None:
        return existing
    org = Organization(id=org_id, name=name, status="active")
    db.add(org)
    db.flush()
    return org


def _get_or_create_user(
    db: Session, *, issuer: str, subject: str, email: str, display_name: str
) -> User:
    existing = db.scalar(select(User).where(User.issuer == issuer, User.subject == subject))
    if existing is not None:
        return existing
    user = User(issuer=issuer, subject=subject, email=email, display_name=display_name)
    db.add(user)
    db.flush()
    return user


def _ensure_membership(
    db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, role: str
) -> None:
    set_tenant_rls_context(db, tenant_id)
    existing = db.scalar(
        select(Membership).where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)
    )
    if existing is None:
        db.add(
            Membership(
                tenant_id=tenant_id,
                id=uuid.uuid4(),
                user_id=user_id,
                role=role,
                status="active",
            )
        )


def seed_synthetic_dataset(
    engine: Engine,
    settings: Settings,
    *,
    shipments_per_tenant: int = 10,
) -> dict[str, int]:
    """Seed two isolated synthetic tenants, demo personas, rules, RFQ, and N shipments/tenant."""
    if settings.app_env not in {"local", "test"}:
        raise RuntimeError("seed_synthetic_dataset is strictly forbidden outside local/test")

    factory = build_session_factory(engine)
    users_by_subject: dict[str, User] = {}

    with factory() as db:
        _get_or_create_org(db, ACME_TENANT_ID, "Acme Freight Synthetic")
        _get_or_create_org(db, BETA_TENANT_ID, "Beta Maritime Synthetic")
        db.commit()

        for spec in DEMO_PERSONAS:
            users_by_subject[spec["subject"]] = _get_or_create_user(
                db,
                issuer=settings.oidc_issuer_url,
                subject=spec["subject"],
                email=spec["email"],
                display_name=spec["display_name"],
            )
        db.commit()

        for spec in DEMO_PERSONAS:
            tid = ACME_TENANT_ID if spec["tenant"] == "acme" else BETA_TENANT_ID
            _ensure_membership(
                db, tenant_id=tid, user_id=users_by_subject[spec["subject"]].id, role=spec["role"]
            )
        db.commit()

        # Seed Acme operational fixtures (alias, pricing rules, sample RFQ email + inquiry)
        set_tenant_rls_context(db, ACME_TENANT_ID)
        coord_id = users_by_subject["demo-coord"].id
        reviewer_id = users_by_subject["demo-reviewer"].id
        pricing_id = users_by_subject["demo-pricing"].id

        if (
            db.scalar(
                select(InboundAlias).where(
                    InboundAlias.tenant_id == ACME_TENANT_ID,
                    InboundAlias.alias_address == "rfq@acme.example.invalid",
                )
            )
            is None
        ):
            db.add(
                InboundAlias(
                    tenant_id=ACME_TENANT_ID,
                    id=uuid.uuid4(),
                    alias_address="rfq@acme.example.invalid",
                    provider="mock_webhook",
                    provider_account_binding="acme-demo-acct",
                    enabled=True,
                    verified_at=datetime.now(UTC),
                )
            )

        if (
            db.scalar(
                select(PricingRule).where(
                    PricingRule.tenant_id == ACME_TENANT_ID, PricingRule.rule_ref == "SUR_DEMO"
                )
            )
            is None
        ):
            db.add_all(
                [
                    PricingRule(
                        tenant_id=ACME_TENANT_ID,
                        id=uuid.uuid4(),
                        rule_ref="SUR_DEMO",
                        rule_version="1.0.0",
                        rule_kind="surcharge",
                        status="approved",
                        config_json={
                            "tax_rate": "0",
                            "lines": [
                                {
                                    "charge_code": "HANDLING",
                                    "calc_type": "fixed",
                                    "amount": "100.00",
                                },
                                {
                                    "charge_code": "FIXED_FUEL",
                                    "calc_type": "fixed",
                                    "amount": "50.00",
                                },
                                {
                                    "charge_code": "MARKUP",
                                    "calc_type": "fixed",
                                    "amount": "100.00",
                                },
                            ],
                        },
                        created_by_user_id=pricing_id,
                        approved_by_user_id=reviewer_id,
                    ),
                    PricingRule(
                        tenant_id=ACME_TENANT_ID,
                        id=uuid.uuid4(),
                        rule_ref="VOL_DEMO_6000",
                        rule_version="1.0.0",
                        rule_kind="volumetric",
                        status="approved",
                        config_json={"divisor_cm3_per_kg": "6000", "require_volume": True},
                        created_by_user_id=pricing_id,
                        approved_by_user_id=reviewer_id,
                    ),
                ]
            )
        db.commit()

        set_tenant_rls_context(db, ACME_TENANT_ID)
        if db.scalar(select(Email).where(Email.tenant_id == ACME_TENANT_ID)) is None:
            raw_body = (
                "Need air freight quote from FRA to ORD for 350 kg (1.5 cbm), "
                "STANDARD service, ready 2026-06-20."
            )
            raw_obj = StoredObject(
                tenant_id=ACME_TENANT_ID,
                id=uuid.uuid4(),
                object_key=f"{ACME_TENANT_ID}/seed-rfq.eml",
                sha256=hashlib.sha256(raw_body.encode("utf-8")).hexdigest(),
                size_bytes=len(raw_body),
                declared_mime="message/rfc822",
                detected_mime="text/plain",
                scan_state="clean",
                retention_deadline=datetime.now(UTC) + timedelta(days=90),
            )
            db.add(raw_obj)
            db.flush()
            email = Email(
                tenant_id=ACME_TENANT_ID,
                id=uuid.uuid4(),
                provider="mock_webhook",
                account_id="acme-demo-acct",
                provider_event_id="seed-acme-rfq-1",
                message_id="<seed-acme-rfq-1@shipper.example.invalid>",
                received_at=datetime.now(UTC),
                sender="buyer@shipper.example.invalid",
                recipient_alias="rfq@acme.example.invalid",
                subject="Air RFQ FRA to ORD 350 kg",
                sanitized_text_preview=raw_body,
                raw_object_id=raw_obj.id,
                classification="rfq",
                scan_state="clean",
            )
            db.add(email)
            db.flush()
            extract_inquiry_from_email(
                db,
                tenant_id=ACME_TENANT_ID,
                email_id=email.id,
                settings=settings,
                actor_user_id=coord_id,
                correlation_id="seed-g2",
                commit=False,
            )
            db.commit()

        # Bulk-seed customers & N shipments per tenant in batches (TC-28 scale dataset)
        total_inserted = 0
        for tid, tag, owner_sub in (
            (ACME_TENANT_ID, "ACME", "demo-coord"),
            (BETA_TENANT_ID, "BETA", "demo-admin-b"),
        ):
            set_tenant_rls_context(db, tid)
            cust = db.scalar(
                select(Customer).where(
                    Customer.tenant_id == tid, Customer.external_ref == f"SEED-{tag}-CUST"
                )
            )
            if cust is None:
                cust = Customer(
                    tenant_id=tid,
                    id=uuid.uuid4(),
                    name=f"{tag} Synthetic Shipper",
                    external_ref=f"SEED-{tag}-CUST",
                    contact_email=f"shipper@{tag.lower()}.example.invalid",
                    status="active",
                )
                db.add(cust)
                db.flush()

            existing_count = len(
                list(
                    db.scalars(
                        select(Shipment.id).where(Shipment.tenant_id == tid)
                    ).all()
                )
            )
            needed = max(0, shipments_per_tenant - existing_count)
            owner_id = users_by_subject[owner_sub].id
            batch: list[Shipment] = []
            for idx in range(existing_count + 1, existing_count + needed + 1):
                batch.append(
                    Shipment(
                        tenant_id=tid,
                        id=uuid.uuid4(),
                        customer_id=cust.id,
                        external_ref=f"{tag}-SHP-{idx:05d}",
                        mode="air" if idx % 2 == 0 else "ocean",
                        origin_code="FRA" if idx % 2 == 0 else "CNSHA",
                        destination_code="ORD" if idx % 2 == 0 else "USLAX",
                        status="planned",
                        owner_user_id=owner_id,
                    )
                )
                if len(batch) >= 1000:
                    db.add_all(batch)
                    db.flush()
                    batch.clear()
            if batch:
                db.add_all(batch)
            db.commit()
            total_inserted += needed

    return {"shipments_inserted": total_inserted, "tenants_seeded": 2}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Seed synthetic FreightOps workspace & G2 dataset."
    )
    parser.add_argument("--shipments-per-tenant", type=int, default=10)
    parser.add_argument("--database-url", type=str, default=None)
    args = parser.parse_args()

    cfg = get_settings()
    if args.database_url:
        cfg = Settings(
            app_env="test",
            oidc_mode="mock",
            model_gateway_mode="mock",
            database_url=args.database_url,
            secret_key=SecretStr(secrets.token_urlsafe(32)),
        )
    engine = build_engine(cfg)
    result = seed_synthetic_dataset(
        engine, cfg, shipments_per_tenant=max(0, args.shipments_per_tenant)
    )
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
