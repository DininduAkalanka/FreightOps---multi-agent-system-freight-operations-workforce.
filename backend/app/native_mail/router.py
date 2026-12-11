"""FastAPI routes for P1 native mailbox OAuth connectors (FR-24, TC-23)."""

from __future__ import annotations

import uuid
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.auth.dependencies import (
    TenantContext,
    get_db,
    get_settings_dep,
    require_roles,
    require_sensitive_roles,
)
from app.core.config import Settings
from app.documents.storage import ObjectStoragePort
from app.integrations.native_mail import NativeMailPort
from app.native_mail.schemas import (
    MailOAuthCallbackIn,
    MailOAuthConnectionListOut,
    MailOAuthConnectionOut,
    MailOAuthRevokeIn,
    MailOAuthStartIn,
    MailOAuthStartOut,
    NativeMailSyncOut,
)
from app.native_mail.service import (
    complete_mail_oauth_callback,
    list_mail_oauth_connections,
    revoke_mail_oauth_connection,
    start_mail_oauth_connection,
    sync_native_mailbox,
)

router = APIRouter(prefix="/mail-connections", tags=["native-mail-oauth"])


def _optional_mail_adapter(request: Request) -> NativeMailPort | None:
    return cast(
        NativeMailPort | None,
        getattr(request.app.state, "native_mail_adapter", None),
    )


def _object_storage(request: Request) -> ObjectStoragePort:
    return cast(ObjectStoragePort, request.app.state.object_storage)


@router.post("/start", response_model=MailOAuthStartOut, status_code=status.HTTP_201_CREATED)
def start_mail_oauth_endpoint(
    payload: MailOAuthStartIn,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_sensitive_roles("tenant_admin", "manager")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> MailOAuthStartOut:
    """Start state-bound least-privilege OAuth consent flow for a tenant mailbox."""
    return start_mail_oauth_connection(
        db,
        settings=settings,
        ctx=ctx,
        payload=payload,
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/{connection_id}/callback", response_model=MailOAuthConnectionOut)
def complete_mail_oauth_callback_endpoint(
    connection_id: uuid.UUID,
    payload: MailOAuthCallbackIn,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_sensitive_roles("tenant_admin", "manager")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> MailOAuthConnectionOut:
    """Verify OAuth state + account binding and encrypt token reference."""
    return complete_mail_oauth_callback(
        db,
        settings=settings,
        ctx=ctx,
        connection_id=connection_id,
        payload=payload,
        adapter=_optional_mail_adapter(request),
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.get("", response_model=MailOAuthConnectionListOut)
def list_mail_connections_endpoint(
    ctx: Annotated[
        TenantContext,
        Depends(require_roles("tenant_admin", "manager", "coordinator")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> MailOAuthConnectionListOut:
    """List tenant OAuth mailbox connections without exposing tokens."""
    return list_mail_oauth_connections(db, settings=settings, ctx=ctx)


@router.post("/{connection_id}/sync", response_model=NativeMailSyncOut)
def sync_native_mailbox_endpoint(
    connection_id: uuid.UUID,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_roles("tenant_admin", "manager", "coordinator")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> NativeMailSyncOut:
    """Fetch read-only messages from an active OAuth mailbox into tenant Inbox."""
    return sync_native_mailbox(
        db,
        settings=settings,
        ctx=ctx,
        connection_id=connection_id,
        object_storage=_object_storage(request),
        adapter=_optional_mail_adapter(request),
        correlation_id=getattr(request.state, "trace_id", None),
    )


@router.post("/{connection_id}/revoke", response_model=MailOAuthConnectionOut)
def revoke_mail_connection_endpoint(
    connection_id: uuid.UUID,
    payload: MailOAuthRevokeIn,
    request: Request,
    ctx: Annotated[
        TenantContext,
        Depends(require_sensitive_roles("tenant_admin", "manager")),
    ],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> MailOAuthConnectionOut:
    """Revoke OAuth token, clear stored reference, and stop all future calls."""
    return revoke_mail_oauth_connection(
        db,
        settings=settings,
        ctx=ctx,
        connection_id=connection_id,
        payload=payload,
        adapter=_optional_mail_adapter(request),
        correlation_id=getattr(request.state, "trace_id", None),
    )
