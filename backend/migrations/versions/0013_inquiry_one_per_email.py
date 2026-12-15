"""At most one inquiry per source email in a tenant.

Manual entry and AI extraction both check for an existing inquiry before they create one and
serialize on the email row, but only a database rule makes the guarantee hold for any writer.
Inquiries without an email (entered by hand) are not affected.

If a database already holds two inquiries for one email, creating the index fails and the
migration stops without changing data; resolve the duplicates by hand first.

Revision ID: 0013_inquiry_one_per_email
Revises: 0012_p2_invoice_reconcile
Create Date: 2026-12-14
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_inquiry_one_per_email"
down_revision: str | Sequence[str] | None = "0012_p2_invoice_reconcile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WHERE = sa.text("email_id IS NOT NULL")


def upgrade() -> None:
    op.create_index(
        "uq_inquiries_tenant_email",
        "inquiries",
        ["tenant_id", "email_id"],
        unique=True,
        postgresql_where=_WHERE,
        sqlite_where=_WHERE,
    )


def downgrade() -> None:
    op.drop_index("uq_inquiries_tenant_email", table_name="inquiries")
