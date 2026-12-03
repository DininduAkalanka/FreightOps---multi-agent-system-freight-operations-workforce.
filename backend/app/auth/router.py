"""Authentication and identity routes (/api/v1/me and local mock-OIDC helper)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedPrincipal,
    get_current_principal,
    get_db,
    get_settings_dep,
)
from app.auth.mock_oidc import MockOIDCAdapter
from app.core.config import Settings
from app.core.database import set_user_lookup_rls_context
from app.organizations.models import Membership, Organization

router = APIRouter(tags=["auth"])


class ActiveMembershipSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    membership_id: uuid.UUID
    tenant_id: uuid.UUID
    organization_name: str
    role: str
    status: str


class MeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    issuer: str
    subject: str
    email: str
    display_name: str
    mfa_verified: bool
    memberships: list[ActiveMembershipSummary]


class MockTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=3, max_length=320)
    display_name: str = Field(min_length=1, max_length=200)
    mfa_verified: bool = True
    tenant_id: uuid.UUID | None = None


class MockTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token_type label, not a credential
    mock: bool = True
    warning: str = "Synthetic local/test mock token only; never valid in staging/production."


@router.get("/me", response_model=MeResponse)
def get_me(
    response: Response,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MeResponse:
    """Return authenticated user identity and active tenant memberships (FR-01, FR-02)."""
    response.headers["Cache-Control"] = "no-store"
    set_user_lookup_rls_context(db, principal.user.id)
    rows = db.execute(
        select(Membership, Organization.name)
        .join(Organization, Organization.id == Membership.tenant_id)
        .where(
            Membership.user_id == principal.user.id,
            Membership.status == "active",
            Organization.status == "active",
        )
        .order_by(Membership.created_at.asc(), Membership.id.asc())
    ).all()
    summaries = [
        ActiveMembershipSummary(
            membership_id=m.id,
            tenant_id=m.tenant_id,
            organization_name=org_name,
            role=m.role,
            status=m.status,
        )
        for m, org_name in rows
    ]
    return MeResponse(
        user_id=principal.user.id,
        issuer=principal.user.issuer,
        subject=principal.user.subject,
        email=principal.user.email,
        display_name=principal.user.display_name,
        mfa_verified=principal.identity.mfa_verified,
        memberships=summaries,
    )


def create_mock_auth_router() -> APIRouter:
    """Create mock-OIDC token issuance router for local/test development ONLY."""
    mock_router = APIRouter(tags=["auth-mock"])

    @mock_router.post("/auth/mock-token", response_model=MockTokenResponse)
    def issue_mock_token(
        payload: MockTokenRequest,
        response: Response,
        settings: Settings = Depends(get_settings_dep),
    ) -> MockTokenResponse:
        response.headers["Cache-Control"] = "no-store"
        adapter = MockOIDCAdapter(settings)
        token = adapter.issue_mock_token(
            subject=payload.subject,
            email=payload.email,
            display_name=payload.display_name,
            mfa_verified=payload.mfa_verified,
            tenant_id=str(payload.tenant_id) if payload.tenant_id else None,
        )
        return MockTokenResponse(access_token=token)

    return mock_router
