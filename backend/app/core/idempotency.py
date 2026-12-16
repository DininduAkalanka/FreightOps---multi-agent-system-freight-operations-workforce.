"""Idempotency-Key persistence and payload-hash conflict checking (api-contract.md)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    PrimaryKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.database import Base, lock_until_transaction_ends
from app.core.errors import AppProblemError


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
    if existing.request_hash != request_hash:
        raise AppProblemError(
            status_code=status.HTTP_409_CONFLICT,
            code="IDEMPOTENCY_CONFLICT",
            title="Idempotency-Key reused with different payload",
            detail="The provided Idempotency-Key was already used for a different request body.",
        )
    return existing.response_status, existing.response_body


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
