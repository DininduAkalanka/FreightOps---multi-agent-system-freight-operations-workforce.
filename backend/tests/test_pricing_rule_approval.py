"""FR-11/SEC-08: pricing rules take effect only after a different person approves them."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from app.audit.models import AuditEvent
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import build_session_factory
from app.organizations.models import Membership, User
from app.quotations.service import _load_rate_and_rules
from app.rates.models import PricingRule
from app.rates.rule_config import check_rule_config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine
from tests.conftest import SeededTenants

_URL = "/api/v1/pricing-rules"
_VOLUMETRIC = {"divisor_cm3_per_kg": "6000", "require_volume": True}


@pytest.fixture
def as_role(
    test_settings: Settings,
    mock_oidc: MockOIDCAdapter,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
) -> Any:
    """Headers for a new member of tenant A (or B) holding one role."""

    def build(role: str, *, name: str = "", mfa: bool = True, tenant_b: bool = False) -> Any:
        subject = f"sub-rules-{role}{name}"
        email = f"{subject}@x.example.invalid"
        tenant_id = seeded_tenants.tenant_b_id if tenant_b else seeded_tenants.tenant_a_id
        with build_session_factory(sqlite_engine)() as db:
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
            db.commit()
        token = mock_oidc.issue_mock_token(
            subject=subject, email=email, display_name=role, mfa_verified=mfa
        )
        return {"Authorization": f"Bearer {token}", "X-Tenant-ID": str(tenant_id)}

    return build


def _create(client: TestClient, headers: Any, version: str = "1.0.0") -> str:
    response = client.post(
        _URL,
        headers=headers,
        json={
            "rule_ref": "VOL",
            "rule_version": version,
            "rule_kind": "volumetric",
            "config_json": _VOLUMETRIC,
        },
    )
    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert response.json()["approved_by_user_id"] is None
    return str(response.json()["id"])


def _usable(engine: Engine, tenants: SeededTenants) -> dict[str, str]:
    with build_session_factory(engine)() as db:
        _, _, rules = _load_rate_and_rules(
            db, tenant_id=tenants.tenant_a_id, rate_version_id=None
        )
        return {ref: rule.rule_version for ref, rule in rules.items()}


def test_a_rule_is_unused_until_someone_else_approves_it(
    client: TestClient, as_role: Any, sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    creator = as_role("manager")
    rule_id = _create(client, creator)
    approve = f"{_URL}/{rule_id}/approve"
    assert _usable(sqlite_engine, seeded_tenants) == {}

    own = client.post(approve, headers=creator)
    assert (own.status_code, own.json()["code"]) == (403, "SELF_APPROVAL_FORBIDDEN")
    for headers in (
        as_role("pricing_officer"),
        as_role("coordinator"),
        as_role("reviewer", name="-no-mfa", mfa=False),
    ):
        assert client.post(approve, headers=headers).status_code == 403
    other_tenant = client.post(approve, headers=as_role("reviewer", name="-b", tenant_b=True))
    assert other_tenant.status_code == 404
    assert _usable(sqlite_engine, seeded_tenants) == {}

    reviewer = as_role("reviewer")
    approved = client.post(approve, headers=reviewer)
    assert (approved.status_code, approved.json()["status"]) == (200, "approved")
    assert _usable(sqlite_engine, seeded_tenants) == {"VOL": "1.0.0"}
    again = client.post(approve, headers=reviewer)
    assert (again.status_code, again.json()["code"]) == (409, "PRICING_RULE_NOT_DRAFT")

    with build_session_factory(sqlite_engine)() as db:
        actions = set(db.scalars(select(AuditEvent.action)).all())
    assert {"pricing_rule.approved", "pricing_rule.approve_denied"} <= actions


def test_approving_a_version_replaces_the_one_in_use(
    client: TestClient, as_role: Any, sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    creator, reviewer = as_role("pricing_officer"), as_role("reviewer")
    first = _create(client, creator)
    assert client.post(f"{_URL}/{first}/approve", headers=reviewer).status_code == 200
    second = _create(client, creator, "2.0.0")
    # A draft does not disturb the version in use.
    assert _usable(sqlite_engine, seeded_tenants) == {"VOL": "1.0.0"}

    assert client.post(f"{_URL}/{second}/approve", headers=reviewer).status_code == 200
    assert _usable(sqlite_engine, seeded_tenants) == {"VOL": "2.0.0"}
    statuses = {r["rule_version"]: r["status"] for r in client.get(_URL, headers=reviewer).json()}
    assert statuses == {"1.0.0": "superseded", "2.0.0": "approved"}
    back = client.post(f"{_URL}/{first}/approve", headers=reviewer)
    assert back.status_code == 409


@pytest.mark.parametrize(
    ("config", "expected"), [(_VOLUMETRIC, 200), ({"divisor_cm3_per_kg": "0"}, 422)]
)
def test_a_rule_its_creator_approved_before_counts_as_a_draft(
    client: TestClient,
    as_role: Any,
    sqlite_engine: Engine,
    seeded_tenants: SeededTenants,
    config: dict[str, Any],
    expected: int,
) -> None:
    reviewer = as_role("reviewer")
    rule_id = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(
            PricingRule(
                tenant_id=seeded_tenants.tenant_a_id,
                id=rule_id,
                rule_ref="OLD",
                rule_kind="volumetric",
                status="approved",
                config_json=config,
                created_by_user_id=seeded_tenants.admin_a_user_id,
                approved_by_user_id=seeded_tenants.admin_a_user_id,
            )
        )
        db.commit()
    assert _usable(sqlite_engine, seeded_tenants) == {}
    assert client.get(_URL, headers=reviewer).json()[0]["status"] == "draft"
    response = client.post(f"{_URL}/{rule_id}/approve", headers=reviewer)
    assert response.status_code == expected
    assert (_usable(sqlite_engine, seeded_tenants) == {"OLD": "1.0.0"}) is (expected == 200)


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        ("volumetric", {}),
        ("volumetric", {"divisor_cm3_per_kg": "0"}),
        ("volumetric", {"divisor_cm3_per_kg": "NaN"}),
        ("volumetric", {"divisor_cm3_per_kg": 6000.5}),
        ("volumetric", {"divisor_cm3_per_kg": True}),
        ("volumetric", {"divisor_cm3_per_kg": "6000", "require_volume": "false"}),
        ("volumetric", {"divisor_cm3_per_kg": "6000", "extra": 1}),
        ("surcharge", {"tax_rate": "18"}),
        ("surcharge", {"lines": [{"charge_code": "A"}]}),
        ("surcharge", {"lines": [{"charge_code": "A", "amount": "-1"}]}),
        ("surcharge", {"lines": [{"charge_code": "A", "amount": "1E+999999"}]}),
        ("surcharge", {"lines": [{"charge_code": "A", "amount": "1", "calc_type": "per_day"}]}),
        ("surcharge", {"lines": [{"charge_code": "A", "amount": "1", "description": None}]}),
        ("surcharge", {"lines": [{"charge_code": "A", "amount": "1", "currency": "XYZ"}]}),
        ("fx", {}),
        ("fx", {"pairs": {"EUR->USD": "0"}, "expires_on": "2026-12-31"}),
        ("fx", {"pairs": {"EURUSD": "1.1"}, "expires_on": "2026-12-31"}),
        ("fx", {"pairs": {"EUR->EUR": "1"}, "expires_on": "2026-12-31"}),
        ("fx", {"pairs": {"EUR->USD": "1.1"}, "expires_on": "soon"}),
        ("fx", {"pairs": {"EUR->USD": "1.1"}}),
    ],
)
def test_wrong_settings_are_refused(kind: str, config: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="config_json"):
        check_rule_config(kind, config)


def test_correct_settings_are_accepted() -> None:
    check_rule_config("volumetric", {"divisor_cm3_per_kg": 6000})
    check_rule_config(
        "surcharge",
        {
            "tax_rate": "0.18",
            "lines": [{"charge_code": "A", "description": "B", "amount": "1.5", "currency": "EUR"}],
        },
    )
    check_rule_config("fx", {"pairs": {"EUR->USD": "1.10"}, "expires_on": "2026-12-31"})


def test_wrong_settings_are_reported_by_the_api(client: TestClient, as_role: Any) -> None:
    response = client.post(
        _URL,
        headers=as_role("manager"),
        json={"rule_ref": "VOL", "rule_kind": "volumetric", "config_json": {}},
    )
    assert response.status_code == 422
    assert "divisor_cm3_per_kg" in response.json()["errors"][0]["reason"]


def test_standalone_tax_rules_are_refused_and_never_replace_a_rule_in_use(
    client: TestClient, as_role: Any, sqlite_engine: Engine, seeded_tenants: SeededTenants
) -> None:
    creator = as_role("pricing_officer", name="-tax")
    reviewer = as_role("reviewer", name="-tax")
    refused = client.post(
        _URL,
        headers=creator,
        json={"rule_ref": "SUR_TAX", "rule_kind": "tax", "config_json": {"tax_rate": "0.18"}},
    )
    assert refused.status_code == 422

    surcharge = client.post(
        _URL,
        headers=creator,
        json={
            "rule_ref": "SUR_TAX",
            "rule_kind": "surcharge",
            "config_json": {"tax_rate": "0.18"},
        },
    ).json()
    approved = client.post(f"{_URL}/{surcharge['id']}/approve", headers=reviewer)
    assert approved.status_code == 200

    # A tax draft saved before this kind was refused, with the reference of the rule in use.
    old_id = uuid.uuid4()
    with build_session_factory(sqlite_engine)() as db:
        db.add(
            PricingRule(
                tenant_id=seeded_tenants.tenant_a_id,
                id=old_id,
                rule_ref="SUR_TAX",
                rule_version="0.9.0",
                rule_kind="tax",
                status="draft",
                config_json={"tax_rate": "0.18"},
                created_by_user_id=seeded_tenants.admin_a_user_id,
            )
        )
        db.commit()
    res = client.post(f"{_URL}/{old_id}/approve", headers=reviewer)
    assert res.status_code == 422
    assert res.json()["code"] == "PRICING_RULE_INVALID"
    assert "surcharge" in res.json()["detail"]

    listed = client.get(_URL, headers=reviewer).json()
    states = {r["id"]: r["status"] for r in listed}
    assert states[str(old_id)] == "draft"
    assert states[surcharge["id"]] == "approved"
