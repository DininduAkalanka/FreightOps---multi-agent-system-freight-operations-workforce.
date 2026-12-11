"""Domain services for invitations, membership revocation, and inbound routing aliases."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import AuthenticatedPrincipal, TenantContext
from app.core.database import set_tenant_rls_context
from app.core.errors import AppProblemError
from app.organizations.models import (
    InboundAlias,
    Invitation,
    Membership,
    Organization,
    User,
)
from app.organizations.schemas import (
    InboundAliasCreate,
    InvitationCreate,
    MembershipRoleUpdate,
)


def _is_expired(invitation: Invitation) -> bool:
    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(tz=UTC)


def effective_invitation_status(invitation: Invitation) -> str:
    """Report a pending invitation past its deadline as expired, as acceptance treats it."""
    if invitation.status == "pending" and _is_expired(invitation):
        return "expired"
    return invitation.status


def create_invitation(
    db: Session,
    *,
    ctx: TenantContext,
    payload: InvitationCreate,
) -> Invitation:
    """Create a tenant-scoped invitation and emit an audit event (FR-03, SEC-09)."""
    # Serializes invitations, so two administrators cannot invite the same email at once.
    _require_still_admin(ctx, _lock_active_admins(db, tenant_id=ctx.tenant_id))
    already_member = db.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(
            Membership.tenant_id == ctx.tenant_id,
            Membership.status == "active",
            func.lower(User.email) == payload.email,
        )
        .limit(1)
    )
    if already_member is not None:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="MEMBERSHIP_EXISTS",
            title="Already a member",
            detail="This person is already an active member of the workspace.",
        )
    pending = db.scalars(
        select(Invitation)
        .where(
            Invitation.tenant_id == ctx.tenant_id,
            Invitation.email == payload.email,
            Invitation.status == "pending",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    for row in pending:
        # An expired invitation must not block a new one.
        if _is_expired(row):
            row.status = "expired"
            row.version += 1
    if any(row.status == "pending" for row in pending):
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INVITATION_EXISTS",
            title="Pending invitation already exists",
            detail="A pending invitation already exists for this email in the workspace.",
        )

    invitation = Invitation(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        email=payload.email,
        role=payload.role,
        status="pending",
        invited_by_membership_id=ctx.membership.id,
        expires_at=datetime.now(tz=UTC) + timedelta(hours=payload.expires_in_hours),
    )
    db.add(invitation)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="membership.invited",
        resource_type="invitation",
        resource_id=str(invitation.id),
        policy_result="allowed",
        delta={"invited_email": payload.email, "role": payload.role},
    )
    return invitation


def accept_invitation(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    tenant_id: uuid.UUID,
    invitation_id: uuid.UUID,
) -> Membership:
    """Accept a pending invitation matching the authenticated user's verified email."""
    if not principal.identity.email_verified:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="EMAIL_NOT_VERIFIED",
            title="Email address not verified",
            detail="Your identity provider has not verified your email address.",
        )
    org = db.scalar(
        select(Organization).where(Organization.id == tenant_id, Organization.status == "active")
    )
    if org is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INVITATION_NOT_FOUND",
            title="Invitation not found",
            detail="No matching pending invitation was found.",
        )

    # Set tenant RLS context only for this specific invitation lookup & acceptance.
    set_tenant_rls_context(db, tenant_id)
    invitation = db.scalar(
        select(Invitation)
        .where(
            Invitation.tenant_id == tenant_id,
            Invitation.id == invitation_id,
        )
        .with_for_update()
    )
    if invitation is None or invitation.status != "pending":
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INVITATION_NOT_FOUND",
            title="Invitation not found",
            detail="No matching pending invitation was found.",
        )

    # The token's current email, not the one stored at first sign-in: it may have changed.
    if invitation.email.lower() != principal.identity.email.lower():
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="INVITATION_EMAIL_MISMATCH",
            title="Invitation recipient mismatch",
            detail="Authenticated user email does not match the invitation.",
        )

    if _is_expired(invitation):
        invitation.status = "expired"
        invitation.version += 1
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="INVITATION_EXPIRED",
            title="Invitation expired",
            detail="This workspace invitation has expired.",
        )

    existing = db.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == principal.user.id,
        )
    )
    if existing is not None:
        if existing.status == "active":
            raise AppProblemError(
                status_code=status.HTTP_409_CONFLICT,
                code="MEMBERSHIP_EXISTS",
                title="Membership already active",
                detail="User already has an active membership in this workspace.",
            )
        existing.role = invitation.role
        existing.status = "active"
        existing.version += 1
        membership = existing
    else:
        membership = Membership(
            tenant_id=tenant_id,
            id=uuid.uuid4(),
            user_id=principal.user.id,
            role=invitation.role,
            status="active",
        )
        db.add(membership)

    invitation.status = "accepted"
    invitation.version += 1
    record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_kind="user",
        actor_id=str(principal.user.id),
        action="membership.accepted",
        resource_type="membership",
        resource_id=str(membership.id),
        policy_result="allowed",
        delta={"role": membership.role, "invitation_id": str(invitation.id)},
    )
    return membership


def cancel_invitation(
    db: Session,
    *,
    ctx: TenantContext,
    invitation_id: uuid.UUID,
) -> Invitation:
    """Cancel a pending invitation (FR-03). Repeating the call changes nothing."""
    _require_still_admin(ctx, _lock_active_admins(db, tenant_id=ctx.tenant_id))
    invitation = db.scalar(
        select(Invitation)
        .where(Invitation.tenant_id == ctx.tenant_id, Invitation.id == invitation_id)
        .with_for_update()
    )
    if invitation is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="INVITATION_NOT_FOUND",
            title="Invitation not found",
            detail="No matching invitation exists in this workspace.",
        )
    if invitation.status == "accepted":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="INVITATION_ALREADY_ACCEPTED",
            title="Invitation already accepted",
            detail="This person has joined. Remove the member instead.",
        )
    if invitation.status != "pending":
        return invitation

    invitation.status = "revoked"
    invitation.version += 1
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="membership.invitation_cancelled",
        resource_type="invitation",
        resource_id=str(invitation.id),
        policy_result="allowed",
        delta={"invited_email": invitation.email, "role": invitation.role},
    )
    return invitation


def _require_still_admin(ctx: TenantContext, active_admins: set[uuid.UUID]) -> None:
    """Refuse a caller who lost the admin role while waiting for the lock."""
    if ctx.membership.id not in active_admins:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="FORBIDDEN_ROLE",
            title="Insufficient permissions",
            detail="Your workspace role is not permitted to perform this action.",
        )


def _lock_active_admins(db: Session, *, tenant_id: uuid.UUID) -> set[uuid.UUID]:
    """Lock active admins so concurrent removals cannot leave the tenant without one."""
    return set(
        db.scalars(
            select(Membership.id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.role == "tenant_admin",
                Membership.status == "active",
            )
            .order_by(Membership.id)
            .with_for_update()
        ).all()
    )


def _load_membership(
    db: Session, *, tenant_id: uuid.UUID, membership_id: uuid.UUID
) -> Membership:
    """Load and lock a membership, reading its current state after any wait for the lock."""
    target = db.scalar(
        select(Membership)
        .where(Membership.tenant_id == tenant_id, Membership.id == membership_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if target is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="MEMBERSHIP_NOT_FOUND",
            title="Membership not found",
            detail="No matching membership exists in this workspace.",
        )
    return target


def _protect_last_admin(target: Membership, active_admins: set[uuid.UUID]) -> None:
    if target.id in active_admins and len(active_admins) <= 1:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="LAST_ADMIN_PROTECTED",
            title="Cannot remove the last active tenant admin",
            detail="Assign another active tenant_admin first.",
        )


def change_membership_role(
    db: Session,
    *,
    ctx: TenantContext,
    membership_id: uuid.UUID,
    payload: MembershipRoleUpdate,
) -> Membership:
    """Change another active member's role (FR-03). Roles are re-read on every request."""
    active_admins = _lock_active_admins(db, tenant_id=ctx.tenant_id)
    target = _load_membership(db, tenant_id=ctx.tenant_id, membership_id=membership_id)
    _require_still_admin(ctx, active_admins)
    if target.id == ctx.membership.id:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="OWN_ROLE_CHANGE_FORBIDDEN",
            title="Cannot change your own role",
            detail="Another tenant administrator must change your role.",
        )
    if target.status != "active":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="MEMBERSHIP_NOT_ACTIVE",
            title="Member is not active",
            detail="Only an active member's role can be changed.",
        )
    if target.version != payload.expected_version:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="VERSION_CONFLICT",
            title="Member changed",
            detail="This member was changed by someone else. Reload and try again.",
        )
    if target.role == payload.role:
        return target
    _protect_last_admin(target, active_admins)

    previous_role = target.role
    target.role = payload.role
    target.version += 1
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="membership.role_changed",
        resource_type="membership",
        resource_id=str(target.id),
        policy_result="allowed",
        delta={
            "user_id": str(target.user_id),
            "previous_role": previous_role,
            "new_role": payload.role,
        },
    )
    return target


def revoke_membership(
    db: Session,
    *,
    ctx: TenantContext,
    membership_id: uuid.UUID,
) -> Membership:
    """Revoke a tenant membership while protecting the last active tenant_admin (FR-03)."""
    active_admins = _lock_active_admins(db, tenant_id=ctx.tenant_id)
    target = _load_membership(db, tenant_id=ctx.tenant_id, membership_id=membership_id)
    _require_still_admin(ctx, active_admins)

    if target.status == "revoked":
        return target

    _protect_last_admin(target, active_admins)

    target.status = "revoked"
    target.version += 1
    # A leftover invitation must not let a removed member straight back in.
    member_email = select(func.lower(User.email)).where(User.id == target.user_id)
    db.execute(
        update(Invitation)
        .where(
            Invitation.tenant_id == ctx.tenant_id,
            Invitation.status == "pending",
            Invitation.email == member_email.scalar_subquery(),
        )
        .values(status="revoked", version=Invitation.version + 1)
        .execution_options(synchronize_session=False)
    )
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="membership.revoked",
        resource_type="membership",
        resource_id=str(target.id),
        policy_result="allowed",
        delta={"revoked_user_id": str(target.user_id), "previous_role": target.role},
    )
    return target


def create_inbound_alias(
    db: Session,
    *,
    ctx: TenantContext,
    payload: InboundAliasCreate,
) -> InboundAlias:
    """Bind a verified inbound forwarding alias to the active tenant (FR-03)."""
    alias = InboundAlias(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        alias_address=payload.alias_address,
        provider=payload.provider,
        provider_account_binding=payload.provider_account_binding,
        enabled=True,
        verified_at=datetime.now(tz=UTC),
    )
    db.add(alias)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        # Never disclose which tenant owns a conflicting alias.
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="ALIAS_UNAVAILABLE",
            title="Inbound alias unavailable",
            detail="The requested inbound alias address cannot be registered.",
        ) from exc

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="inbound_alias.created",
        resource_type="inbound_alias",
        resource_id=str(alias.id),
        policy_result="allowed",
        delta={
            "alias_address": alias.alias_address,
            "provider": alias.provider,
        },
    )
    return alias
