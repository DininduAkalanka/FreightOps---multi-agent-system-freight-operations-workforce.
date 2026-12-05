"""P1 native mailbox OAuth connections and carrier tracking events with FORCE RLS.

Revision ID: 0011_p1_mail_and_tracking
Revises: 0010_p1_outbound_effects
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_p1_mail_and_tracking"
down_revision: str | Sequence[str] | None = "0010_p1_outbound_effects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mail_oauth_connections",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("mailbox_address", sa.String(length=320), nullable=False),
        sa.Column("account_binding", sa.String(length=128), nullable=False),
        sa.Column(
            "granted_scopes_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("oauth_state_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_token_ref", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="pending_consent",
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "revoked_by_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_mail_oauth_connections"),
    )
    op.create_index(
        "idx_mail_oauth_tenant_status",
        "mail_oauth_connections",
        ["tenant_id", "status"],
    )

    op.create_table(
        "tracking_events",
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shipment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("provider_event_id", sa.String(length=160), nullable=False),
        sa.Column("event_code", sa.String(length=64), nullable=False),
        sa.Column("normalized_status", sa.String(length=32), nullable=False),
        sa.Column("location_code", sa.String(length=32), nullable=True),
        sa.Column("event_timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_eta", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "raw_payload_json",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("tenant_id", "id", name="pk_tracking_events"),
        sa.UniqueConstraint(
            "tenant_id",
            "shipment_id",
            "provider_name",
            "provider_event_id",
            name="uq_tracking_events_dedupe",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            name="fk_tracking_events_shipment",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "idx_tracking_events_shipment_ts",
        "tracking_events",
        ["tenant_id", "shipment_id", "event_timestamp"],
    )

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("mail_oauth_connections", "tracking_events"):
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
                GRANT SELECT, INSERT, UPDATE ON mail_oauth_connections TO freightops_app;
                GRANT SELECT, INSERT ON tracking_events TO freightops_app;
              END IF;
            END
            $$;
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("tracking_events", "mail_oauth_connections"):
            op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation ON {tbl}")

    op.drop_index("idx_tracking_events_shipment_ts", table_name="tracking_events")
    op.drop_table("tracking_events")
    op.drop_index("idx_mail_oauth_tenant_status", table_name="mail_oauth_connections")
    op.drop_table("mail_oauth_connections")
