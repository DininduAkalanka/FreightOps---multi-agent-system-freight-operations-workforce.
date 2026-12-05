"""Alembic environment configuration using dedicated migration credentials when provided."""

from __future__ import annotations

from logging.config import fileConfig

import app.approvals.models  # noqa: F401
import app.audit.models  # noqa: F401
import app.core.idempotency  # noqa: F401
import app.customers.models  # noqa: F401
import app.documents.models  # noqa: F401
import app.exceptions.models  # noqa: F401
import app.finance.models  # noqa: F401
import app.inbox.models  # noqa: F401
import app.inquiries.models  # noqa: F401
import app.knowledge.models  # noqa: F401
import app.native_mail.models  # noqa: F401
import app.organizations.models  # noqa: F401
import app.outbound.models  # noqa: F401
import app.privacy.models  # noqa: F401
import app.quotations.models  # noqa: F401
import app.rates.models  # noqa: F401
import app.shipments.models  # noqa: F401
import app.tracking.models  # noqa: F401
import app.usage.models  # noqa: F401
import app.workflows.models  # noqa: F401
from alembic import context
from app.core.config import get_settings
from app.core.database import Base
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    settings = get_settings()
    return settings.migration_database_url or settings.database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    cfg_section = config.get_section(config.config_ini_section, {})
    cfg_section["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(
        cfg_section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
