"""Native OAuth mailbox consent lifecycle, Fernet token protection, and sync ingestion."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import TenantContext
from app.core.config import Settings
from app.core.errors import AppProblemError, FieldErrorDetail
from app.documents.models import StoredObject
from app.documents.security import scrub_email_html
from app.documents.storage import ObjectStoragePort
from app.inbox.models import Email
from app.integrations.native_mail import (
    ALLOWED_MAIL_SCOPES,
    NativeMailPort,
    build_native_mail_adapter,
)
from app.native_mail.models import MailOAuthConnection
from app.native_mail.schemas import (
    MailOAuthCallbackIn,
    MailOAuthConnectionListOut,
    MailOAuthConnectionOut,
    MailOAuthRevokeIn,
    MailOAuthStartIn,
    MailOAuthStartOut,
    NativeMailSyncOut,
)


def _assert_native_mail_enabled(settings: Settings) -> None:
    if not settings.enable_native_mail:
        raise AppProblemError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="FEATURE_DISABLED",
            title="Native mail OAuth integration disabled",
            detail="P1 Native Mail OAuth is disabled by configuration.",
        )


def _fernet_for_settings(settings: Settings) -> Fernet:
    digest = hashlib.sha256(settings.secret_key.get_secret_value().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _encrypt_tokens(settings: Settings, *, access_token: str, refresh_token: str) -> str:
    payload = json.dumps(
        {"access_token": access_token, "refresh_token": refresh_token},
        sort_keys=True,
    ).encode("utf-8")
    return _fernet_for_settings(settings).encrypt(payload).decode("ascii")


def _decrypt_tokens(settings: Settings, encrypted_ref: str) -> tuple[str, str]:
    try:
        raw = _fernet_for_settings(settings).decrypt(encrypted_ref.encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
        return str(parsed["access_token"]), str(parsed["refresh_token"])
    except (InvalidToken, KeyError, ValueError, TypeError) as exc:
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="OAUTH_TOKEN_UNUSABLE",
            title="OAuth token reference invalid",
            detail="Stored OAuth credential could not be decrypted; reconnect mailbox.",
        ) from exc


def _serialize_connection(row: MailOAuthConnection) -> MailOAuthConnectionOut:
    return MailOAuthConnectionOut(
        id=row.id,
        tenant_id=row.tenant_id,
        provider=row.provider,
        mailbox_address=row.mailbox_address,
        account_binding=row.account_binding,
        granted_scopes=list(row.granted_scopes_json),
        status=row.status,
        has_encrypted_token=bool(row.encrypted_token_ref),
        last_synced_at=row.last_synced_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def start_mail_oauth_connection(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    payload: MailOAuthStartIn,
    correlation_id: str | None = None,
) -> MailOAuthStartOut:
    """Validate least-privilege scopes and initiate OAuth state-bound consent."""
    _assert_native_mail_enabled(settings)
    allowed_set = ALLOWED_MAIL_SCOPES.get(payload.provider, frozenset())
    requested = [s.strip() for s in payload.scopes if s.strip()]
    disallowed = [s for s in requested if s not in allowed_set]
    if not requested or disallowed:
        raise AppProblemError(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="INVALID_OAUTH_SCOPE",
            title="Over-broad or invalid OAuth scope",
            detail=(
                "Only read-only mailbox scopes from the approved provider allowlist are allowed."
            ),
            errors=[
                FieldErrorDetail(
                    field="scopes",
                    reason=f"disallowed scopes: {', '.join(disallowed) or 'empty'}",
                )
            ],
        )

    state_token = secrets.token_urlsafe(24)
    state_hash = hashlib.sha256(state_token.encode("utf-8")).hexdigest()
    conn = MailOAuthConnection(
        tenant_id=ctx.tenant_id,
        id=uuid.uuid4(),
        provider=payload.provider,
        mailbox_address=payload.mailbox_address.strip().lower(),
        account_binding=payload.account_binding.strip(),
        granted_scopes_json=list(dict.fromkeys(requested)),
        oauth_state_hash=state_hash,
        status="pending_consent",
        created_by_user_id=ctx.user.id,
    )
    db.add(conn)
    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="native_mail.oauth_started",
        resource_type="mail_oauth_connection",
        resource_id=str(conn.id),
        policy_result="allowed",
        delta={"provider": conn.provider, "scopes": conn.granted_scopes_json},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(conn)

    auth_url = (
        f"https://oauth.{conn.provider}.example.invalid/authorize"
        f"?client_id=freightops-synthetic&state={state_token}"
    )
    return MailOAuthStartOut(
        connection_id=conn.id,
        provider=conn.provider,
        mailbox_address=conn.mailbox_address,
        account_binding=conn.account_binding,
        granted_scopes=list(conn.granted_scopes_json),
        status=conn.status,
        state=state_token,
        authorization_url=auth_url,
    )


def complete_mail_oauth_callback(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    connection_id: uuid.UUID,
    payload: MailOAuthCallbackIn,
    adapter: NativeMailPort | None = None,
    correlation_id: str | None = None,
) -> MailOAuthConnectionOut:
    """Validate OAuth state and account binding before storing Fernet-encrypted token."""
    _assert_native_mail_enabled(settings)
    conn = db.scalar(
        select(MailOAuthConnection).where(
            MailOAuthConnection.tenant_id == ctx.tenant_id,
            MailOAuthConnection.id == connection_id,
        )
    )
    if conn is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="MAIL_CONNECTION_NOT_FOUND",
            title="Mailbox connection not found",
            detail="No OAuth mailbox connection exists in this tenant with that ID.",
        )
    if conn.status != "pending_consent":
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OAUTH_STATE_NOT_PENDING",
            title="Connection is not awaiting OAuth callback",
            detail=f"Connection in state '{conn.status}' cannot complete callback.",
        )

    provided_hash = hashlib.sha256(payload.state.strip().encode("utf-8")).hexdigest()
    if not hmac.compare_digest(provided_hash, conn.oauth_state_hash):
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="native_mail.oauth_state_rejected",
            resource_type="mail_oauth_connection",
            resource_id=str(conn.id),
            policy_result="denied",
            delta={"reason": "state_mismatch"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OAUTH_STATE_MISMATCH",
            title="Invalid OAuth state parameter",
            detail="OAuth callback state failed cryptographic validation.",
        )

    if payload.account_binding.strip() != conn.account_binding:
        record_audit_event(
            db,
            tenant_id=ctx.tenant_id,
            actor_kind="user",
            actor_id=str(ctx.user.id),
            action="native_mail.cross_account_rejected",
            resource_type="mail_oauth_connection",
            resource_id=str(conn.id),
            policy_result="denied",
            delta={"reason": "cross_account_binding_mismatch"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="CROSS_ACCOUNT_MISMATCH",
            title="Mailbox account binding mismatch",
            detail="OAuth callback account does not match tenant connection binding.",
        )

    active_adapter = adapter or build_native_mail_adapter(settings)
    exchanged = active_adapter.exchange_code(
        provider=conn.provider,
        code=payload.code.strip(),
        account_binding=conn.account_binding,
        scopes=tuple(conn.granted_scopes_json),
    )
    # Someone may have revoked or finished this connection during the provider call.
    db.refresh(conn, with_for_update=True)
    if conn.status != "pending_consent":
        current_status, provider = conn.status, conn.provider
        db.rollback()
        # Nothing will use this new token, so do not leave it valid.
        active_adapter.revoke_token(provider=provider, refresh_token=exchanged.refresh_token)
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="OAUTH_STATE_NOT_PENDING",
            title="Connection is not awaiting OAuth callback",
            detail=f"Connection in state '{current_status}' cannot complete callback.",
        )
    conn.encrypted_token_ref = _encrypt_tokens(
        settings,
        access_token=exchanged.access_token,
        refresh_token=exchanged.refresh_token,
    )
    conn.status = "active"
    conn.updated_at = datetime.now(tz=UTC)
    conn.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="native_mail.oauth_connected",
        resource_type="mail_oauth_connection",
        resource_id=str(conn.id),
        policy_result="allowed",
        delta={"provider": conn.provider, "account_binding": conn.account_binding},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(conn)
    return _serialize_connection(conn)


def list_mail_oauth_connections(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
) -> MailOAuthConnectionListOut:
    """List tenant OAuth mailbox connections cleanly without sensitive credentials."""
    _assert_native_mail_enabled(settings)
    rows = list(
        db.scalars(
            select(MailOAuthConnection)
            .where(MailOAuthConnection.tenant_id == ctx.tenant_id)
            .order_by(MailOAuthConnection.created_at.desc())
        ).all()
    )
    return MailOAuthConnectionListOut(
        items=[_serialize_connection(r) for r in rows],
        total=len(rows),
    )


def revoke_mail_oauth_connection(
    db: Session,
    *,
    settings: Settings,
    ctx: TenantContext,
    connection_id: uuid.UUID,
    payload: MailOAuthRevokeIn,
    adapter: NativeMailPort | None = None,
    correlation_id: str | None = None,
) -> MailOAuthConnectionOut:
    """Revoke OAuth token, wipe encrypted credential reference, and halt future syncs."""
    _assert_native_mail_enabled(settings)
    conn = db.scalar(
        select(MailOAuthConnection).where(
            MailOAuthConnection.tenant_id == ctx.tenant_id,
            MailOAuthConnection.id == connection_id,
        )
    )
    if conn is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="MAIL_CONNECTION_NOT_FOUND",
            title="Mailbox connection not found",
            detail="No OAuth mailbox connection exists in this tenant with that ID.",
        )

    active_adapter = adapter or build_native_mail_adapter(settings)
    revoked_token_ref = conn.encrypted_token_ref
    if revoked_token_ref:
        _, refresh_tok = _decrypt_tokens(settings, revoked_token_ref)
        active_adapter.revoke_token(provider=conn.provider, refresh_token=refresh_tok)

    db.refresh(conn, with_for_update=True)
    if conn.encrypted_token_ref not in (None, revoked_token_ref):
        # The consent finished meanwhile: its token was not revoked at the provider above.
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="MAIL_CONNECTION_CHANGED",
            title="Mailbox connection changed",
            detail="This mailbox connection has just been activated. Revoke it again.",
        )

    now = datetime.now(tz=UTC)
    conn.encrypted_token_ref = None
    conn.status = "revoked"
    conn.revoked_by_user_id = ctx.user.id
    conn.revoked_at = now
    conn.updated_at = now
    conn.version += 1

    record_audit_event(
        db,
        tenant_id=ctx.tenant_id,
        actor_kind="user",
        actor_id=str(ctx.user.id),
        action="native_mail.oauth_revoked",
        resource_type="mail_oauth_connection",
        resource_id=str(conn.id),
        policy_result="allowed",
        delta={"reason": payload.reason.strip()[:200]},
        correlation_id=correlation_id,
    )
    db.commit()
    db.refresh(conn)
    return _serialize_connection(conn)


def sync_native_mailbox(
    db: Session,
    *,
    settings: Settings,
    object_storage: ObjectStoragePort,
    connection_id: uuid.UUID,
    ctx: TenantContext | None = None,
    tenant_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    adapter: NativeMailPort | None = None,
    correlation_id: str | None = None,
    commit: bool = True,
) -> NativeMailSyncOut:
    """Fetch read-only messages via active OAuth connection into deduplicated Email rows."""
    _assert_native_mail_enabled(settings)
    effective_tenant_id = ctx.tenant_id if ctx is not None else tenant_id
    if effective_tenant_id is None:
        raise ValueError("sync_native_mailbox requires ctx or tenant_id")
    effective_actor_id = ctx.user.id if ctx is not None else actor_user_id
    actor_kind = "user" if effective_actor_id is not None else "system"
    actor_id_str = str(effective_actor_id) if effective_actor_id is not None else "worker-p1-mail"

    conn = db.scalar(
        select(MailOAuthConnection).where(
            MailOAuthConnection.tenant_id == effective_tenant_id,
            MailOAuthConnection.id == connection_id,
        )
    )
    if conn is None:
        raise AppProblemError(
            status_code=status.HTTP_404_NOT_FOUND,
            code="MAIL_CONNECTION_NOT_FOUND",
            title="Mailbox connection not found",
            detail="No OAuth mailbox connection exists in this tenant with that ID.",
        )
    if conn.status != "active" or not conn.encrypted_token_ref:
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="CONNECTION_REVOKED",
            title="Mailbox connection revoked or inactive",
            detail="Revoked or pending OAuth connections cannot invoke provider sync.",
        )

    access_token, _ = _decrypt_tokens(settings, conn.encrypted_token_ref)
    active_adapter = adapter or build_native_mail_adapter(settings)
    result = active_adapter.fetch_messages(
        tenant_id=effective_tenant_id,
        provider=conn.provider,
        account_binding=conn.account_binding,
        access_token=access_token,
    )

    # Locked only now, after the provider call: copies of a sync store each message once, and
    # messages are not stored for a connection that was revoked meanwhile.
    db.refresh(conn, with_for_update=True)
    if conn.status != "active":
        raise AppProblemError(
            status_code=status.HTTP_403_FORBIDDEN,
            code="CONNECTION_REVOKED",
            title="Mailbox connection revoked or inactive",
            detail="Revoked or pending OAuth connections cannot invoke provider sync.",
        )

    if result.outcome == "AUTH_REVOKED":
        now = datetime.now(tz=UTC)
        conn.status = "revoked"
        conn.encrypted_token_ref = None
        conn.revoked_at = now
        conn.updated_at = now
        conn.version += 1
        record_audit_event(
            db,
            tenant_id=effective_tenant_id,
            actor_kind="system",
            actor_id=conn.provider,
            action="native_mail.provider_token_revoked",
            resource_type="mail_oauth_connection",
            resource_id=str(conn.id),
            policy_result="denied",
            delta={"reason": "auth_revoked_by_provider"},
            correlation_id=correlation_id,
        )
        db.commit()
        raise AppProblemError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="OAUTH_TOKEN_REVOKED",
            title="OAuth mailbox token revoked",
            detail="Provider rejected token; connection disabled until re-authorized.",
        )

    if result.outcome == "UNAVAILABLE":
        raise AppProblemError(
            status_code=status.HTTP_502_BAD_GATEWAY,
            code="MAIL_PROVIDER_UNAVAILABLE",
            title="Mailbox provider unavailable",
            detail=result.error_detail or "Native mail provider unavailable.",
        )

    ingested = 0
    deduplicated = 0
    seen_event_ids: set[str] = set()
    now = result.fetched_at
    for msg in result.messages:
        if msg.provider_event_id in seen_event_ids:
            deduplicated += 1
            continue
        seen_event_ids.add(msg.provider_event_id)

        existing = db.scalar(
            select(Email).where(
                Email.tenant_id == effective_tenant_id,
                Email.provider == conn.provider,
                Email.account_id == conn.account_binding,
                Email.provider_event_id == msg.provider_event_id,
            )
        )
        if existing is not None:
            deduplicated += 1
            continue

        clean_preview = scrub_email_html(msg.body_text)[:10_000]
        raw_bytes = clean_preview.encode("utf-8")
        stored_blob = object_storage.put_object(tenant_id=effective_tenant_id, data=raw_bytes)
        obj_id = uuid.uuid4()

        db.add(
            StoredObject(
                tenant_id=effective_tenant_id,
                id=obj_id,
                object_key=stored_blob.object_key,
                sha256=stored_blob.sha256,
                size_bytes=stored_blob.size_bytes,
                declared_mime="text/plain",
                detected_mime="text/plain",
                scan_state="clean",
                retention_deadline=now + timedelta(days=365),
            )
        )
        db.flush()
        db.add(
            Email(
                tenant_id=effective_tenant_id,
                id=uuid.uuid4(),
                provider=conn.provider,
                account_id=conn.account_binding,
                provider_event_id=msg.provider_event_id,
                message_id=msg.message_id,
                received_at=msg.received_at,
                sender=msg.sender,
                recipient_alias=msg.recipient,
                subject=msg.subject,
                sanitized_text_preview=clean_preview,
                raw_object_id=obj_id,
                classification="pending",
                scan_state="clean",
            )
        )
        ingested += 1

    conn.last_synced_at = now
    conn.updated_at = now
    conn.version += 1
    record_audit_event(
        db,
        tenant_id=effective_tenant_id,
        actor_kind=actor_kind,
        actor_id=actor_id_str,
        action="native_mail.synced",
        resource_type="mail_oauth_connection",
        resource_id=str(conn.id),
        policy_result="allowed",
        delta={"fetched": len(result.messages), "ingested": ingested, "deduplicated": deduplicated},
        correlation_id=correlation_id,
    )
    if commit:
        db.commit()
    else:
        db.flush()

    return NativeMailSyncOut(
        connection_id=conn.id,
        fetched_count=len(result.messages),
        ingested_count=ingested,
        deduplicated_count=deduplicated,
        synced_at=now,
    )
