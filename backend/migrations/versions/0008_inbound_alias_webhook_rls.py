"""Add scoped webhook lookup RLS policy on inbound_aliases for non-owner runtime role."""

from __future__ import annotations

from alembic import op

revision = "0008_inbound_alias_webhook_rls"
down_revision = "0007_m7_privacy_governance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE POLICY inbound_aliases_webhook_lookup ON inbound_aliases
            FOR SELECT
            USING (
                NULLIF(current_setting('app.lookup_inbound_alias', true), '') IS NOT NULL
                AND alias_address = NULLIF(current_setting('app.lookup_inbound_alias', true), '')
                AND provider = NULLIF(
                    current_setting('app.lookup_inbound_provider', true), ''
                )
                AND provider_account_binding = NULLIF(
                    current_setting('app.lookup_inbound_account', true), ''
                )
                AND enabled = true
            )
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP POLICY IF EXISTS inbound_aliases_webhook_lookup ON inbound_aliases")
