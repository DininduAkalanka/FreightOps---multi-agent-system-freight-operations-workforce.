"""M3 AI intelligence: extraction_runs, inquiries, inquiry_revisions, field_evidence, RLS.

Revision ID: 0003_m3_inquiries_extraction_evidence
Revises: 0002_m2_inbox_quarantine_jobs
Create Date: 2026-12-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_m3_inquiries_extraction_evidence"
down_revision: str | Sequence[str] | None = "0002_m2_inbox_quarantine_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extraction_runs",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("subject_type", sa.String(length=32), nullable=False),
        sa.Column("subject_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("prompt_id", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=32), nullable=False),
        sa.Column("model_provider", sa.String(length=64), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "warnings",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_extraction_runs"),
    )

    op.create_table(
        "inquiries",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("email_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("customer_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="needs_review"),
        sa.Column("current_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "classification", sa.String(length=64), nullable=False, server_default="unknown"
        ),
        sa.Column(
            "classification_reason", sa.String(length=500), nullable=False, server_default=""
        ),
        sa.Column(
            "review_required", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "warnings",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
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
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_inquiries"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "email_id"],
            ["emails.tenant_id", "emails.id"],
            name="fk_inquiries_email",
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        "ix_inquiries_tenant_status_updated",
        "inquiries",
        ["tenant_id", "status", "updated_at", "id"],
    )

    op.create_table(
        "inquiry_revisions",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("inquiry_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source_kind", sa.String(length=32), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=True),
        sa.Column("origin_code", sa.String(length=32), nullable=True),
        sa.Column("origin_namespace", sa.String(length=32), nullable=True),
        sa.Column("destination_code", sa.String(length=32), nullable=True),
        sa.Column("destination_namespace", sa.String(length=32), nullable=True),
        sa.Column("commodity", sa.String(length=200), nullable=True),
        sa.Column("package_count", sa.Integer(), nullable=True),
        sa.Column("package_type", sa.String(length=64), nullable=True),
        sa.Column("gross_weight", sa.Numeric(16, 4), nullable=True),
        sa.Column("weight_unit", sa.String(length=16), nullable=True),
        sa.Column("volume", sa.Numeric(16, 4), nullable=True),
        sa.Column("volume_unit", sa.String(length=16), nullable=True),
        sa.Column("dimensions_text", sa.String(length=200), nullable=True),
        sa.Column("incoterm", sa.String(length=16), nullable=True),
        sa.Column("readiness_date", sa.Date(), nullable=True),
        sa.Column("correction_reason", sa.String(length=500), nullable=True),
        sa.Column(
            "source_metadata",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "confirmed_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_inquiry_revisions"),
        sa.UniqueConstraint(
            "tenant_id", "inquiry_id", "revision", name="uq_inquiry_revisions_num"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "inquiry_id"],
            ["inquiries.tenant_id", "inquiries.id"],
            name="fk_inquiry_revisions_inquiry",
            ondelete="CASCADE",
        ),
    )

    op.create_table(
        "field_evidence",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("inquiry_revision_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("field_path", sa.String(length=100), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column(
            "bbox",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
        sa.Column("raw_text", sa.String(length=500), nullable=False),
        sa.Column("normalized_value", sa.String(length=500), nullable=True),
        sa.Column("extraction_run_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "review_status", sa.String(length=32), nullable=False, server_default="proposed"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_field_evidence"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "inquiry_revision_id"],
            ["inquiry_revisions.tenant_id", "inquiry_revisions.id"],
            name="fk_field_evidence_revision",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "extraction_run_id"],
            ["extraction_runs.tenant_id", "extraction_runs.id"],
            name="fk_field_evidence_run",
            ondelete="SET NULL",
        ),
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        m3_tables = ("extraction_runs", "inquiries", "inquiry_revisions", "field_evidence")
        for tbl in m3_tables:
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
                  ON extraction_runs, inquiries, inquiry_revisions, field_evidence
                  TO freightops_app;
              END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("field_evidence", "inquiry_revisions", "inquiries", "extraction_runs"):
            op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl}")

    op.drop_table("field_evidence")
    op.drop_table("inquiry_revisions")
    op.drop_index("ix_inquiries_tenant_status_updated", table_name="inquiries")
    op.drop_table("inquiries")
    op.drop_table("extraction_runs")
