"""M5 approvals & manual export gate: approvals table and RLS.

Revision ID: 0005_m5_approvals_export
Revises: 0004_m4_rates_quotes
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_m5_approvals_export"
down_revision: str | Sequence[str] | None = "0004_m4_rates_quotes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approvals",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "action_type", sa.String(length=32), nullable=False, server_default="quote_approval"
        ),
        sa.Column("quote_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_revision_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("revision_num", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "requested_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewer_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("decision", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_approvals"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            name="fk_approvals_quote",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_revision_id"],
            ["quote_revisions.tenant_id", "quote_revisions.id"],
            name="fk_approvals_quote_revision",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_approvals_tenant_decision_created",
        "approvals",
        ["tenant_id", "decision", "created_at", "id"],
    )
    op.create_index(
        "ix_approvals_tenant_quote",
        "approvals",
        ["tenant_id", "quote_id"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE approvals ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE approvals FORCE ROW LEVEL SECURITY")
        op.execute(
            """
            CREATE POLICY approvals_tenant_isolation ON approvals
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
                GRANT SELECT, INSERT, UPDATE ON approvals TO freightops_app;
              END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS approvals_tenant_isolation ON approvals")

    op.drop_index("ix_approvals_tenant_quote", table_name="approvals")
    op.drop_index("ix_approvals_tenant_decision_created", table_name="approvals")
    op.drop_table("approvals")
