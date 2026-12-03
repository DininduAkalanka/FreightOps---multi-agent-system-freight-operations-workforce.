"""Database engine and session helpers (RLS enforcement introduced in M1)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import Settings


def build_engine(settings: Settings) -> Engine:
    """Create SQLAlchemy Engine with pre-ping and bounded connect timeout."""
    connect_args: dict[str, Any] = {}
    if settings.database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = 2
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
        future=True,
    )


def check_database_connectivity(settings: Settings, engine: Engine | None = None) -> bool:
    """Verify PostgreSQL connectivity with a read-only SELECT 1 probe."""
    try:
        target_engine = engine or build_engine(settings)
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
