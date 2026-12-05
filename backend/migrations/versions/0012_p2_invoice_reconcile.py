"""P2 invoice reconciliation variance table with non-payment invariant & FORCE RLS.

Revision ID: 0012_p2_invoice_reconcile
Revises: 0011_p1_mail_and_tracking
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_p2_invoice_reconcile"
down_revision: str | Sequence[str] | None = "0011_p1_mail_and_tracking"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invoice_reconciliations",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_revision_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("exception_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("invoice_number", sa.String(length=128), nullable=False),
        sa.Column("vendor_name", sa.String(length=200), nullable=False),
        sa.Column("quote_currency", sa.String(length=8), nullable=False),
        sa.Column("invoice_currency", sa.String(length=8), nullable=False),
        sa.Column("approved_quote_total", sa.Numeric(20, 6), nullable=False),
        sa.Column("invoice_total", sa.Numeric(20, 6), nullable=False),
        sa.Column("variance_amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("variance_percent", sa.Numeric(10, 4), nullable=True),
        sa.Column(
            "tolerance_amount",
            sa.Numeric(20, 6),
            nullable=False,
            server_default="0",
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "line_mappings_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "payment_authorized",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewed_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_invoice_reconciliations"),
        sa.CheckConstraint(
            "payment_authorized = false",
            name="ck_invoice_reconcile_no_payment",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            name="fk_inv_reconcile_quote",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_revision_id"],
            ["quote_revisions.tenant_id", "quote_revisions.id"],
            name="fk_inv_reconcile_quote_rev",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_inv_reconcile_document",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "exception_id"],
            ["exceptions.tenant_id", "exceptions.id"],
            name="fk_inv_reconcile_exception",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "idx_inv_reconcile_tenant_quote",
        "invoice_reconciliations",
        ["tenant_id", "quote_id", "created_at"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE invoice_reconciliations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE invoice_reconciliations FORCE ROW LEVEL SECURITY")
        op.execute(
            """
            CREATE POLICY invoice_reconciliations_tenant_isolation ON invoice_reconciliations
            USING (
                NULLIF(current_setting('app.current_tenant_id', true), '') IS NOT NULL
                AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            )
            WITH CHECK (
                NULLIF(current_setting('app.current_tenant_id', true), '') IS NOT NULL
                AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            )
            """
        )
        op.execute(
            """
            DO $$
            BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'freightops_app') THEN
                GRANT SELECT, INSERT, UPDATE ON invoice_reconciliations TO freightops_app;
              END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "DROP POLICY IF EXISTS invoice_reconciliations_tenant_isolation "
            "ON invoice_reconciliations"
        )

    op.drop_index("idx_inv_reconcile_tenant_quote", table_name="invoice_reconciliations")
    op.drop_table("invoice_reconciliations")
