"""Analysis results: only the newest of each module stays

Every pipeline upgrade added new rows next to the old ones (up to six per
module and mail), while every reader takes the newest (latest_results). The
older rows go; from now on store_results replaces them. On Postgres the space
is reused for new rows (autovacuum); VACUUM FULL analysis_result returns it to
the system.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-07 07:00:00
"""
from alembic import op


revision = '0035'
down_revision = '0034'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # one statement for both databases; IN (not NOT IN) is planned as a hashed semi-join
    op.execute("DELETE FROM analysis_result WHERE id IN ("
               "SELECT id FROM (SELECT id, row_number() OVER (PARTITION BY message_id, module ORDER BY id DESC) AS n "
               "FROM analysis_result) AS older WHERE n > 1)")


def downgrade() -> None:
    pass    # the removed rows were superseded; nothing read them
