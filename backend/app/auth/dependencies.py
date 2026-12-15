"""FastAPI authentication, active-membership tenant context, and RBAC dependencies."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass

from fastapi import Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.mock_oidc import MockOIDCAdapter
from app.auth.oidc_jwks import JWKS_OIDCAdapter
from app.auth.ports import OIDCVerifierPort, VerifiedIdentity
from app.core.config import Settings
from app.core.database import (
    set_tenant_rls_context,
    set_user_lookup_rls_context,
)
from app.core.errors import AppProblemError
from app.organizations.models import (
    PRIVILEGED_MFA_ROLES,
    Membership,
    Organization,
    User,
)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Verified user record before tenant selection."""

    identity: VerifiedIdentity
    user: User


@dataclass(frozen=True)
class TenantContext:
    """Verified active tenant membership and bound DB session context."""

    tenant_id: uuid.UUID
    organization: Organization
    user: User
    membership: Membership
    mfa_verified: bool
    authenticated_at: int | None = None


def get_settings_dep(request: Request) -> Settings:
    """Retrieve app Settings from FastAPI state."""
    return request.app.state.settings  # type: ignore[no-any-return]


def get_db(request: Request) -> Generator[Session]:
    """Provide a transactional SQLAlchemy session closed on exit."""
    session_factory = request.app.state.session_factory
    session: Session = session_factory()
    try:
        yield session
    finally:
        session.close()


def get_oidc_verifier(
    request: Request,
    settings: Settings = Depends(get_settings_dep),
) -> OIDCVerifierPort:
    """Resolve configured OIDC verifier (mock or cached JWKS verifier)."""
    if settings.oidc_mode == "mock" and settings.app_env in {"local", "test"}:
        return MockOIDCAdapter(settings)
    if settings.oidc_mode == "oidc" and settings.oidc_jwks_url:
        cached = getattr(request.app.state, "oidc_verifier", None)
        if isinstance(cached, JWKS_OIDCAdapter):
            return cached
        verifier = JWKS_OIDCAdapter(settings)
        request.app.state.oidc_verifier = verifier
        return verifier
    raise AppProblemError(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        code="OIDC_PROVIDER_UNCONFIGURED",
        title="OIDC provider not configured",
        detail="Real OIDC verification requires approved oidc_jwks_url configuration.",
    )


def _find_user(db: Session, identity: VerifiedIdentity) -> User | None:
    return db.scalar(
        select(User).where(
            User.issuer == identity.issuer,
            User.subject == identity.subject,
        )
    )


def _find_or_create_user(db: Session, identity: VerifiedIdentity) -> User:
    """Load the user, or create it on first sign-in.

    A new person's browser can send several requests at once. Only one can create the user;
    the others hit the unique identity rule and must use the user that was just created.
    """
    user = _find_user(db, identity)
    if user is not None:
        return user
    user = User(
        id=uuid.uuid4(),
        issuer=identity.issuer,
        subject=identity.subject,
        email=identity.email,
        display_name=identity.display_name,
        status="active",
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_user(db, identity)
        if existing is None:
            raise
        return existing
    db.refresh(user)
    return user


def get_current_principal(
    authorization: str | None = Header(default=None),
    verifier: OIDCVerifierPort = Depends(get_oidc_verifier),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    """Authenticate Bearer token and load/upsert active global user identity."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHENTICATED",
            title="Authentication required",
            detail="Missing or invalid Authorization Bearer token.",
        )
    token = authorization[7:].strip()
    if not token:
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="UNAUTHENTICATED",
            title="Authentication required",
            detail="Empty Bearer token.",
        )

    identity = verifier.verify_bearer_token(token)

    user = _find_or_create_user(db, identity)
    if user.status != "active":
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="USER_INACTIVE",
            title="Account inactive",
            detail="This user identity is disabled.",
        )

    return AuthenticatedPrincipal(identity=identity, user=user)


def get_tenant_context(
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    x_tenant_id: str | None = Header(default=None, alias="X-Tenant-ID"),
    db: Session = Depends(get_db),
) -> TenantContext:
    """Verify active membership for requested tenant and bind PostgreSQL RLS context."""
    raw_tenant_id = x_tenant_id or principal.identity.token_tenant_id
    if not raw_tenant_id:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="TENANT_CONTEXT_REQUIRED",
            title="Tenant context required",
            detail="Specify an active tenant via X-Tenant-ID or token claim.",
        )
    try:
        tenant_uuid = uuid.UUID(raw_tenant_id.strip())
    except ValueError as exc:
        raise AppProblemError(
            status_code=status.HTTP_400_BAD_REQUEST,
            code="INVALID_TENANT_ID",
            title="Invalid tenant identifier",
            detail="X-Tenant-ID must be a valid UUID.",
        ) from exc

    # Use self-lookup RLS context solely to verify this user's active membership.
    set_user_lookup_rls_context(db, principal.user.id)
    membership = db.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_uuid,
            Membership.user_id == principal.user.id,
            Membership.status == "active",
        )
    )
    if membership is None:
        # Never disclose whether tenant_uuid exists to unauthorized callers.
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="TENANT_ACCESS_DENIED",
            title="Tenant access denied",
            detail="No active membership exists for this workspace.",
        )

    org = db.scalar(
        select(Organization).where(
            Organization.id == tenant_uuid,
            Organization.status == "active",
        )
    )
    if org is None:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="TENANT_INACTIVE",
            title="Workspace unavailable",
            detail="This workspace is not active.",
        )

    # Bind authoritative transaction-local tenant_id for PostgreSQL RLS.
    set_tenant_rls_context(db, tenant_uuid)
    request.state.tenant_pseudonym = str(tenant_uuid)[:8]

    if membership.role in PRIVILEGED_MFA_ROLES and not principal.identity.mfa_verified:
        record_audit_event(
            db,
            tenant_id=tenant_uuid,
            actor_kind="user",
            actor_id=str(principal.user.id),
            action="auth.privileged_access_denied",
            resource_type="membership",
            resource_id=str(membership.id),
            policy_result="denied",
            delta={"reason": "mfa_required", "role": membership.role},
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="MFA_REQUIRED",
            title="Multi-factor authentication required",
            detail="Privileged workspace roles require an MFA-verified session.",
        )

    return TenantContext(
        tenant_id=tenant_uuid,
        organization=org,
        user=principal.user,
        membership=membership,
        mfa_verified=principal.identity.mfa_verified,
        authenticated_at=principal.identity.authenticated_at,
    )


def require_roles(
    *allowed_roles: str,
    require_mfa: bool = False,
    require_recent_sign_in: bool = False,
) -> Callable[..., TenantContext]:
    """Dependency factory enforcing server-side RBAC, MFA and recent sign-in."""

    allowed = frozenset(allowed_roles)

    def _checker(
        ctx: TenantContext = Depends(get_tenant_context),
        settings: Settings = Depends(get_settings_dep),
        db: Session = Depends(get_db),
    ) -> TenantContext:
        if ctx.membership.role not in allowed:
            record_audit_event(
                db,
                tenant_id=ctx.tenant_id,
                actor_kind="user",
                actor_id=str(ctx.user.id),
                action="rbac.denied",
                resource_type="route",
                resource_id="role_check",
                policy_result="denied",
                delta={"role": ctx.membership.role, "required_roles": sorted(allowed)},
            )
            db.commit()
            raise AppProblemError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="FORBIDDEN_ROLE",
                title="Insufficient permissions",
                detail="Your workspace role is not permitted to perform this action.",
            )
        if require_mfa and not ctx.mfa_verified:
            raise AppProblemError(
                status_code=status.HTTP_403_FORBIDDEN,
                code="MFA_REQUIRED",
                title="Multi-factor authentication required",
                detail="This sensitive action requires MFA verification.",
            )
        if require_recent_sign_in:
            signed_in = ctx.authenticated_at
            age = None if signed_in is None else time.time() - signed_in
            # Fails closed: an unstated or future sign-in time is never treated as recent.
            if age is None or not -60 <= age <= settings.reauth_max_age_seconds:
                raise AppProblemError(
                    status_code=status.HTTP_403_FORBIDDEN,
                    code="REAUTHENTICATION_REQUIRED",
                    title="Sign in again to continue",
                    detail="This sensitive action requires a recent sign-in. Sign in again.",
                )
        return ctx

    return _checker


def require_sensitive_roles(*allowed_roles: str) -> Callable[..., TenantContext]:
    """Roles plus MFA and a recent sign-in: role changes, exports, deletions, integrations."""
    return require_roles(*allowed_roles, require_mfa=True, require_recent_sign_in=True)
