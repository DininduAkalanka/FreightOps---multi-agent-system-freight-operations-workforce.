"""Idempotency-Key persistence and payload-hash conflict checking (api-contract.md)."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Protocol

from fastapi import Header, status
from pydantic import BaseModel
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
    delete,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base, lock_until_transaction_ends
from app.core.errors import AppProblemError

#: Client-chosen retry key: plain characters only, and no longer than the stored column.
IdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]


class _Created(Protocol):
    """A create response: only its ID is kept for a key."""

    @property
    def id(self) -> uuid.UUID: ...


#: How long a saved key protects against a repeat (owner decision 2026-12-18). After this a key
#: counts as unused, and the scheduled cleanup deletes it.
RETRY_KEY_LIFETIME = timedelta(hours=24)
#: Stored for a key whose request has created its record but not yet saved its response.
_PENDING_STATUS = 0
#: How long a copy waits for the first request to save its response, and how often it looks.
_PENDING_WAIT_SECONDS = 3.0
_PENDING_POLL_SECONDS = 0.05


class IdempotencyRecord(Base):
    """Tenant-scoped idempotency ledger storing request hash and cached response payload."""

    __tablename__ = "idempotency_records"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), default=uuid.uuid4, nullable=False)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    route: Mapped[str] = mapped_column(String(200), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )

    __table_args__ = (
        PrimaryKeyConstraint("tenant_id", "id", name="pk_idempotency_records"),
        UniqueConstraint(
            "tenant_id",
            "actor_id",
            "route",
            "idempotency_key",
            name="uq_idempotency_tenant_actor_route_key",
        ),
    )


def hash_request_payload(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 digest of a request payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lookup_idempotent_response(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID,
    route: str,
    idempotency_key: str,
    request_hash: str,
) -> tuple[int, dict[str, Any]] | None:
    """Return stored response if key matches payload; raise 409 if payload differs.

    A copy sent at the same moment waits here for the first request, then gets its response.
    """
    lock_until_transaction_ends(
        session, "idempotency", str(tenant_id), str(actor_id), route, idempotency_key
    )
    stmt = select(IdempotencyRecord).where(
        IdempotencyRecord.tenant_id == tenant_id,
        IdempotencyRecord.actor_id == actor_id,
        IdempotencyRecord.route == route,
        IdempotencyRecord.idempotency_key == idempotency_key,
    )
    existing = session.scalar(stmt)
    if existing is None:
        return None
    if _is_expired(existing.created_at, datetime.now(tz=UTC)):
        # Held under the key's lock, so no copy can see the key between delete and reuse.
        session.delete(existing)
        session.flush()
        return None
    if existing.request_hash != request_hash:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="IDEMPOTENCY_CONFLICT",
            title="Idempotency-Key reused with different payload",
            detail="The provided Idempotency-Key was already used for a different request body.",
        )
    return existing.response_status, existing.response_body


def _is_expired(created_at: datetime, now: datetime) -> bool:
    if created_at.tzinfo is None:  # SQLite returns stored UTC times without a zone
        created_at = created_at.replace(tzinfo=UTC)
    return created_at <= now - RETRY_KEY_LIFETIME


def purge_expired_idempotency_records(
    session: Session, *, tenant_id: uuid.UUID, now: datetime | None = None
) -> int:
    """Delete one tenant's keys older than ``RETRY_KEY_LIFETIME``; the caller commits.

    Run inside that tenant's RLS context; the explicit tenant filter keeps it correct anyway.
    """
    cutoff = (now or datetime.now(tz=UTC)) - RETRY_KEY_LIFETIME
    result = session.execute(
        delete(IdempotencyRecord)
        .where(
            IdempotencyRecord.tenant_id == tenant_id,
            IdempotencyRecord.created_at <= cutoff,
        )
        .execution_options(synchronize_session=False)
    )
    return int(getattr(result, "rowcount", 0) or 0)


def store_idempotent_response(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID,
    route: str,
    idempotency_key: str,
    request_hash: str,
    response_status: int,
    response_body: dict[str, Any],
) -> None:
    """Persist idempotency record in the current transaction."""
    record = IdempotencyRecord(
        tenant_id=tenant_id,
        id=uuid.uuid4(),
        actor_id=actor_id,
        route=route,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        response_status=response_status,
        response_body=response_body,
    )
    session.add(record)


def run_idempotent_create[Model: _Created](
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID,
    route: str,
    idempotency_key: str | None,
    payload: BaseModel,
    response_status: int,
    create: Callable[[], Model],
    load: Callable[[uuid.UUID], Model],
) -> Model:
    """Run ``create`` at most once per key, for create routes whose service commits itself.

    Before ``create`` runs, a pending record for the key joins the same transaction, so it is
    committed together with the new record or rolled back with it. A copy that arrives
    meanwhile waits for that commit, then sees the pending record and is told the first request
    is still in progress instead of creating again. Without a key, ``create`` simply runs.

    Only the new record's ID is kept for the key, never its content: a retry gets the record as
    it is now through ``load``, so a later privacy deletion or correction is never undone by a
    stored copy, and the ledger holds no names, contacts or prices.
    """
    if idempotency_key is None:
        return create()
    request_hash = hash_request_payload(payload.model_dump(mode="json"))
    cached = lookup_idempotent_response(
        session,
        tenant_id=tenant_id,
        actor_id=actor_id,
        route=route,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
    )
    if cached is not None and cached[0] == _PENDING_STATUS:
        cached = _wait_for_response(
            session,
            tenant_id=tenant_id,
            actor_id=actor_id,
            route=route,
            idempotency_key=idempotency_key,
        )
    if cached is not None:
        if cached[0] == _PENDING_STATUS:
            raise AppProblemError(
                status_code=status.HTTP_409_CONFLICT,
                code="IDEMPOTENCY_IN_PROGRESS",
                title="Request with this Idempotency-Key is not finished",
                detail=(
                    "A request with this Idempotency-Key created its record but did not finish."
                    " Check the list before trying again with a new key."
                ),
            )
        return load(uuid.UUID(str(cached[1]["id"])))
    record_id = uuid.uuid4()
    session.add(
        IdempotencyRecord(
            tenant_id=tenant_id,
            id=record_id,
            actor_id=actor_id,
            route=route,
            idempotency_key=idempotency_key,
            request_hash=request_hash,
            response_status=_PENDING_STATUS,
            response_body={},
        )
    )
    session.flush()
    result = create()
    record = session.get(IdempotencyRecord, (tenant_id, record_id))
    if record is None:  # pragma: no cover - committed with the created record above
        raise RuntimeError("Idempotency record missing after create")
    record.response_status = response_status
    record.response_body = {"id": str(result.id)}
    session.commit()
    return result


def _wait_for_response(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    actor_id: uuid.UUID,
    route: str,
    idempotency_key: str,
) -> tuple[int, dict[str, Any]]:
    """Give the first request a moment to save its response, then return what is stored.

    Reads committed data afresh each time, so the first request's final commit becomes visible.
    """
    stmt = (
        select(IdempotencyRecord)
        .where(
            IdempotencyRecord.tenant_id == tenant_id,
            IdempotencyRecord.actor_id == actor_id,
            IdempotencyRecord.route == route,
            IdempotencyRecord.idempotency_key == idempotency_key,
        )
        .execution_options(populate_existing=True)
    )
    deadline = time.monotonic() + _PENDING_WAIT_SECONDS
    while True:
        record = session.scalar(stmt)
        if record is None:  # pragma: no cover - only a key past its lifetime is removed
            return _PENDING_STATUS, {}
        if record.response_status != _PENDING_STATUS or time.monotonic() >= deadline:
            return record.response_status, record.response_body
        time.sleep(_PENDING_POLL_SECONDS)
