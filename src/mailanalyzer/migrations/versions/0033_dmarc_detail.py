"""DMARC policy and path, time of the DKIM check

* message.dmarc_policy: the policy the sender domain enforces – a DMARC fail is
  worded after it (K02).
* message.dmarc_via: how DMARC passed; "spf_guess" (SPF on a connecting IP that
  was only guessed) never confirms the sender alone (K08).
* message.auth_checked_at: when DKIM was last verified. analyzed_at also moves
  with upgrades that keep the DKIM result, so "checked late" shifted (F1-30, K05).

Filled from the stored results; pipeline version 9 then re-runs the route,
the provider's result, SPF and DMARC for every mail (K54, K58, K04, K08).

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-06 12:00:00
"""
import sqlalchemy as sa
from alembic import op


revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("message", sa.Column("dmarc_policy", sa.String(16), nullable=True))
    op.add_column("message", sa.Column("dmarc_via", sa.String(16), nullable=True))
    op.add_column("message", sa.Column("auth_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE message SET auth_checked_at = (SELECT max(created_at) FROM analysis_result "
               "WHERE analysis_result.message_id = message.id AND analysis_result.module = 'dkim')")
    if op.get_bind().dialect.name != "postgresql":
        return      # the upgrade to pipeline version 9 fills them
    op.execute("UPDATE message m SET "
               "dmarc_policy = CASE WHEN d.pol IN ('quarantine', 'reject') AND coalesce(d.pct, '100') <> '0' "
               "THEN d.pol ELSE 'none' END, "
               "dmarc_via = CASE WHEN m.auth_dmarc <> 'pass' THEN NULL "
               "WHEN d.dkim AND d.spf THEN 'both' WHEN d.dkim THEN 'dkim' WHEN d.spf THEN 'spf' END "
               "FROM (SELECT DISTINCT ON (message_id) message_id, result->>'effective_policy' AS pol, "
               "result->>'pct' AS pct, "
               "coalesce(json_array_length(result->'dkim_aligned_domains'), 0) > 0 AS dkim, "
               "coalesce(result->>'spf_aligned', 'false') = 'true' AS spf "
               "FROM analysis_result WHERE module = 'dmarc' ORDER BY message_id, id DESC) d "
               "WHERE d.message_id = m.id AND d.pol IS NOT NULL")


def downgrade() -> None:
    op.drop_column("message", "auth_checked_at")
    op.drop_column("message", "dmarc_via")
    op.drop_column("message", "dmarc_policy")
