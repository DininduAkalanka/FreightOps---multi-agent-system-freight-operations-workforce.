"""REST routes for memberships, invitations, and inbound routing aliases."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    AuthenticatedPrincipal,
    TenantContext,
    get_current_principal,
    get_db,
    get_settings_dep,
    get_tenant_context,
    require_roles,
    require_sensitive_roles,
)
from app.core.config import Settings
from app.core.database import set_user_lookup_rls_context
from app.core.idempotency import (
    IdempotencyKey,
    hash_request_payload,
    lookup_idempotent_response,
    store_idempotent_response,
)
from app.core.pagination import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    CursorPage,
    decode_cursor,
    encode_cursor,
)
from app.organizations.models import (
    InboundAlias,
    Invitation,
    Membership,
    Organization,
    User,
)
from app.organizations.schemas import (
    InboundAliasCreate,
    InboundAliasOut,
    InvitationCreate,
    InvitationOut,
    MembershipOut,
    MembershipRoleUpdate,
    TenantMemberDetailOut,
)
from app.organizations.service import (
    accept_invitation,
    cancel_invitation,
    change_membership_role,
    create_inbound_alias,
    create_invitation,
    effective_invitation_status,
    revoke_membership,
)

router = APIRouter(tags=["organizations"])


@router.get("/memberships", response_model=list[MembershipOut])
def list_my_active_memberships(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> list[MembershipOut]:
    """Return active memberships for the authenticated user across workspaces (FR-02)."""
    set_user_lookup_rls_context(db, principal.user.id)
    rows = db.scalars(
        select(Membership)
        .join(Organization, Organization.id == Membership.tenant_id)
        .where(
            Membership.user_id == principal.user.id,
            Membership.status == "active",
            Organization.status == "active",
        )
        .order_by(Membership.created_at.asc(), Membership.id.asc())
    ).all()
    return [MembershipOut.model_validate(row) for row in rows]


@router.get("/memberships/tenant", response_model=CursorPage[TenantMemberDetailOut])
def list_tenant_memberships(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    ctx: TenantContext = Depends(require_roles("tenant_admin", "manager")),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[TenantMemberDetailOut]:
    """List memberships inside the active tenant (tenant_admin / manager)."""
    secret = settings.secret_key.get_secret_value()
    route = "/api/v1/memberships/tenant"
    stmt = (
        select(Membership, User.email, User.display_name)
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == ctx.tenant_id)
    )
    if cursor is not None:
        c_time, c_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
        )
        stmt = stmt.where(
            or_(
                Membership.created_at > c_time,
                and_(Membership.created_at == c_time, Membership.id > c_id),
            )
        )
    stmt = stmt.order_by(Membership.created_at.asc(), Membership.id.asc()).limit(limit + 1)
    rows = db.execute(stmt).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    items = [
        TenantMemberDetailOut(
            id=m.id,
            tenant_id=m.tenant_id,
            user_id=m.user_id,
            email=email,
            display_name=display_name,
            role=m.role,
            status=m.status,
            created_at=m.created_at,
            version=m.version,
        )
        for m, email, display_name in page_rows
    ]
    next_cursor = None
    if has_more and page_rows:
        last_m = page_rows[-1][0]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last_m.created_at,
            item_id=last_m.id,
        )
    return CursorPage(items=items, next_cursor=next_cursor, has_more=has_more)


@router.post(
    "/memberships/invitations",
    response_model=InvitationOut,
    status_code=status.HTTP_201_CREATED,
)
def invite_member(
    payload: InvitationCreate,
    response: Response,
    idempotency_key: IdempotencyKey = None,
    ctx: TenantContext = Depends(require_sensitive_roles("tenant_admin")),
    db: Session = Depends(get_db),
) -> InvitationOut:
    """Invite a member to the active tenant (tenant_admin + MFA, FR-03)."""
    route = "POST:/api/v1/memberships/invitations"
    req_hash = hash_request_payload(payload.model_dump(mode="json"))
    if idempotency_key:
        cached = lookup_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if cached is not None:
            # Only the ID is kept for a key: return the invitation as it is now.
            response.status_code = cached[0]
            kept = db.scalar(
                select(Invitation).where(
                    Invitation.tenant_id == ctx.tenant_id,
                    Invitation.id == uuid.UUID(str(cached[1]["id"])),
                )
            )
            if kept is None:  # pragma: no cover - invitations are cancelled, never deleted
                raise RuntimeError("Invitation kept for an idempotency key is missing")
            return _invitation_out(kept)

    invitation = create_invitation(db, ctx=ctx, payload=payload)
    db.flush()
    out = InvitationOut.model_validate(invitation)
    if idempotency_key:
        store_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=status.HTTP_201_CREATED,
            response_body={"id": str(out.id)},
        )
    db.commit()
    return out


def _invitation_out(invitation: Invitation) -> InvitationOut:
    out = InvitationOut.model_validate(invitation)
    return out.model_copy(update={"status": effective_invitation_status(invitation)})


@router.get("/memberships/invitations", response_model=CursorPage[InvitationOut])
def list_tenant_invitations(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    ctx: TenantContext = Depends(require_roles("tenant_admin")),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[InvitationOut]:
    """List the active tenant's invitations, newest first (tenant_admin, FR-03)."""
    secret = settings.secret_key.get_secret_value()
    route = "/api/v1/memberships/invitations"
    stmt = select(Invitation).where(Invitation.tenant_id == ctx.tenant_id)
    if cursor is not None:
        c_time, c_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
        )
        stmt = stmt.where(
            or_(
                Invitation.created_at < c_time,
                and_(Invitation.created_at == c_time, Invitation.id < c_id),
            )
        )
    stmt = stmt.order_by(Invitation.created_at.desc(), Invitation.id.desc()).limit(limit + 1)
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last.created_at,
            item_id=last.id,
        )
    return CursorPage(
        items=[_invitation_out(row) for row in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.delete("/memberships/invitations/{invitation_id}", response_model=InvitationOut)
def delete_tenant_invitation(
    invitation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_sensitive_roles("tenant_admin")),
    db: Session = Depends(get_db),
) -> InvitationOut:
    """Cancel a pending invitation (tenant_admin + MFA + recent sign-in, FR-03)."""
    invitation = cancel_invitation(db, ctx=ctx, invitation_id=invitation_id)
    db.flush()
    out = _invitation_out(invitation)
    db.commit()
    return out


@router.post(
    "/memberships/invitations/{invitation_id}/accept",
    response_model=MembershipOut,
    status_code=status.HTTP_200_OK,
)
def accept_tenant_invitation(
    invitation_id: uuid.UUID,
    x_tenant_id: uuid.UUID = Header(alias="X-Tenant-ID"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> MembershipOut:
    """Accept a pending invitation addressed to the authenticated user's email."""
    membership = accept_invitation(
        db,
        principal=principal,
        tenant_id=x_tenant_id,
        invitation_id=invitation_id,
    )
    db.commit()
    db.refresh(membership)
    return MembershipOut.model_validate(membership)


@router.patch("/memberships/{membership_id}", response_model=MembershipOut)
def update_membership_role(
    membership_id: uuid.UUID,
    payload: MembershipRoleUpdate,
    ctx: TenantContext = Depends(require_sensitive_roles("tenant_admin")),
    db: Session = Depends(get_db),
) -> MembershipOut:
    """Change another active member's role (tenant_admin + MFA + recent sign-in)."""
    membership = change_membership_role(
        db, ctx=ctx, membership_id=membership_id, payload=payload
    )
    db.flush()
    out = MembershipOut.model_validate(membership)
    db.commit()
    return out


@router.delete(
    "/memberships/{membership_id}",
    response_model=MembershipOut,
    status_code=status.HTTP_200_OK,
)
def delete_membership(
    membership_id: uuid.UUID,
    ctx: TenantContext = Depends(require_sensitive_roles("tenant_admin")),
    db: Session = Depends(get_db),
) -> MembershipOut:
    """Revoke a tenant membership (tenant_admin + MFA, FR-03)."""
    revoked = revoke_membership(db, ctx=ctx, membership_id=membership_id)
    db.commit()
    db.refresh(revoked)
    return MembershipOut.model_validate(revoked)


@router.post(
    "/inbound-aliases",
    response_model=InboundAliasOut,
    status_code=status.HTTP_201_CREATED,
)
def register_inbound_alias(
    payload: InboundAliasCreate,
    response: Response,
    idempotency_key: IdempotencyKey = None,
    ctx: TenantContext = Depends(require_sensitive_roles("tenant_admin")),
    db: Session = Depends(get_db),
) -> InboundAliasOut:
    """Configure a verified inbound forwarding alias for the active tenant (FR-03)."""
    route = "POST:/api/v1/inbound-aliases"
    req_hash = hash_request_payload(payload.model_dump(mode="json"))
    if idempotency_key:
        cached = lookup_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
        )
        if cached is not None:
            # Only the ID is kept for a key: return the alias as it is now.
            response.status_code = cached[0]
            kept_alias = db.scalar(
                select(InboundAlias).where(
                    InboundAlias.tenant_id == ctx.tenant_id,
                    InboundAlias.id == uuid.UUID(str(cached[1]["id"])),
                )
            )
            if kept_alias is None:  # pragma: no cover - aliases are disabled, never deleted
                raise RuntimeError("Inbound alias kept for an idempotency key is missing")
            return InboundAliasOut.model_validate(kept_alias)

    alias = create_inbound_alias(db, ctx=ctx, payload=payload)
    db.flush()
    out = InboundAliasOut.model_validate(alias)
    if idempotency_key:
        store_idempotent_response(
            db,
            tenant_id=ctx.tenant_id,
            actor_id=ctx.user.id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            response_status=status.HTTP_201_CREATED,
            response_body={"id": str(out.id)},
        )
    db.commit()
    return out


@router.get("/inbound-aliases", response_model=CursorPage[InboundAliasOut])
def list_inbound_aliases(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    ctx: TenantContext = Depends(get_tenant_context),
    settings: Settings = Depends(get_settings_dep),
    db: Session = Depends(get_db),
) -> CursorPage[InboundAliasOut]:
    """List verified inbound aliases for the active tenant."""
    secret = settings.secret_key.get_secret_value()
    route = "/api/v1/inbound-aliases"
    stmt = select(InboundAlias).where(InboundAlias.tenant_id == ctx.tenant_id)
    if cursor is not None:
        c_time, c_id = decode_cursor(
            cursor,
            secret=secret,
            expected_tenant_id=ctx.tenant_id,
            expected_route=route,
        )
        stmt = stmt.where(
            or_(
                InboundAlias.created_at > c_time,
                and_(InboundAlias.created_at == c_time, InboundAlias.id > c_id),
            )
        )
    stmt = stmt.order_by(InboundAlias.created_at.asc(), InboundAlias.id.asc()).limit(limit + 1)
    rows = db.scalars(stmt).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = None
    if has_more and page_rows:
        last = page_rows[-1]
        next_cursor = encode_cursor(
            secret=secret,
            tenant_id=ctx.tenant_id,
            route=route,
            created_at=last.created_at,
            item_id=last.id,
        )
    return CursorPage(
        items=[InboundAliasOut.model_validate(r) for r in page_rows],
        next_cursor=next_cursor,
        has_more=has_more,
    )
