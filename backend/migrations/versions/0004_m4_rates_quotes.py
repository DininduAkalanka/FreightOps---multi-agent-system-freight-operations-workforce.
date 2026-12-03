"""M4 quotation intelligence: pricing_rules, rate_versions, rate_rows, quotes, RLS.

Revision ID: 0004_m4_rates_quotes
Revises: 0003_m3_inquiries_evidence
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_m4_rates_quotes"
down_revision: str | Sequence[str] | None = "0003_m3_inquiries_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pricing_rules",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rule_ref", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("rule_kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="approved"),
        sa.Column(
            "config_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_pricing_rules"),
        sa.UniqueConstraint(
            "tenant_id", "rule_ref", "rule_version", name="uq_pricing_rules_ref_ver"
        ),
    )

    op.create_table(
        "rate_versions",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("source_object_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("mapping_version", sa.String(length=32), nullable=False, server_default="csv-v1"),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "approved_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_rate_versions"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_object_id"],
            ["stored_objects.tenant_id", "stored_objects.id"],
            name="fk_rate_versions_source_object",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "rate_rows",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rate_version_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("rate_ref", sa.String(length=64), nullable=False),
        sa.Column("carrier_ref", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("origin_namespace", sa.String(length=32), nullable=False),
        sa.Column("origin_code", sa.String(length=32), nullable=False),
        sa.Column("destination_namespace", sa.String(length=32), nullable=False),
        sa.Column("destination_code", sa.String(length=32), nullable=False),
        sa.Column("service", sa.String(length=64), nullable=False),
        sa.Column("basis", sa.String(length=32), nullable=False),
        sa.Column("min_qty", sa.Numeric(16, 4), nullable=False),
        sa.Column("max_qty", sa.Numeric(16, 4), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("unit_amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("minimum_charge", sa.Numeric(20, 6), nullable=False, server_default="0"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("surcharge_rule_ref", sa.String(length=64), nullable=True),
        sa.Column("volumetric_divisor_ref", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_rate_rows"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rate_version_id"],
            ["rate_versions.tenant_id", "rate_versions.id"],
            name="fk_rate_rows_version",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_rate_rows_lane_lookup",
        "rate_rows",
        ["tenant_id", "rate_version_id", "mode", "origin_code", "destination_code"],
    )

    op.create_table(
        "quotes",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("inquiry_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("current_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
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
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_quotes"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["inquiries.tenant_id", "inquiries.id"],
            name="fk_quotes_inquiry",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_quotes_tenant_status_updated",
        "quotes",
        ["tenant_id", "status", "updated_at", "id"],
    )

    op.create_table(
        "quote_revisions",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("inquiry_revision", sa.Integer(), nullable=False),
        sa.Column("rate_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column(
            "input_snapshot",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("rule_version", sa.String(length=64), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("subtotal", sa.Numeric(20, 6), nullable=False),
        sa.Column("total", sa.Numeric(20, 6), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("draft_text", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_quote_revisions"),
        sa.UniqueConstraint("tenant_id", "quote_id", "revision", name="uq_quote_revisions_num"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_id"],
            ["quotes.tenant_id", "quotes.id"],
            name="fk_quote_revisions_quote",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rate_version_id"],
            ["rate_versions.tenant_id", "rate_versions.id"],
            name="fk_quote_revisions_rate_version",
            ondelete="RESTRICT",
        ),
    )

    op.create_table(
        "quote_lines",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_revision_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("line_order", sa.Integer(), nullable=False),
        sa.Column("charge_code", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("basis", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Numeric(16, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(20, 6), nullable=False),
        sa.Column("amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("currency", sa.String(length=8), nullable=False),
        sa.Column("source_rate_row_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_quote_lines"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "quote_revision_id"],
            ["quote_revisions.tenant_id", "quote_revisions.id"],
            name="fk_quote_lines_revision",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_rate_row_id"],
            ["rate_rows.tenant_id", "rate_rows.id"],
            name="fk_quote_lines_rate_row",
            ondelete="RESTRICT",
        ),
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        m4_tables = (
            "pricing_rules",
            "rate_versions",
            "rate_rows",
            "quotes",
            "quote_revisions",
            "quote_lines",
        )
        for tbl in m4_tables:
            op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
            op.execute(
                f"""
                CREATE POLICY {tbl}_tenant_isolation ON {tbl}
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
                GRANT SELECT, INSERT, UPDATE, DELETE
                  ON pricing_rules, rate_versions, rate_rows, quotes, quote_revisions, quote_lines
                  TO freightops_app;
              END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in (
            "quote_lines",
            "quote_revisions",
            "quotes",
            "rate_rows",
            "rate_versions",
            "pricing_rules",
        ):
            op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl}")

    op.drop_table("quote_lines")
    op.drop_table("quote_revisions")
    op.drop_index("ix_quotes_tenant_status_updated", table_name="quotes")
    op.drop_table("quotes")
    op.drop_index("ix_rate_rows_lane_lookup", table_name="rate_rows")
    op.drop_table("rate_rows")
    op.drop_table("rate_versions")
    op.drop_table("pricing_rules")
