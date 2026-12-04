"""Row-level security: shared mail content is changed by the system only

A message row and its analysis results are stored once for every user who has
the mail. Until now a statement running for a user (role ma_rls) could change
such a shared row (for example its DMARC result), add analysis results for a
mail it cannot see and change or delete the results of a shared mail. The
analysis and the clean-up run as the system, so users now may only read them;
an analysis result can only be added for a mail the user has.

Only relevant if the app itself had a mistake; nothing changes for normal use.
On SQLite nothing happens.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-04 19:00:00
"""
from alembic import op


revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None

ACCESS = "message_id IN (SELECT message_id FROM message_access WHERE owner_id = ma_uid())"


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    # 0015: message ma_user_2 = UPDATE; analysis_result ma_user_1 = INSERT, 2 = UPDATE, 3 = DELETE
    op.execute("DROP POLICY IF EXISTS ma_user_2 ON message")
    for name in ("ma_user_1", "ma_user_2", "ma_user_3"):
        op.execute(f"DROP POLICY IF EXISTS {name} ON analysis_result")
    op.execute(f"CREATE POLICY ma_result_insert ON analysis_result FOR INSERT WITH CHECK ({ACCESS})")


def downgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute("DROP POLICY IF EXISTS ma_result_insert ON analysis_result")
    access_id = "id IN (SELECT message_id FROM message_access WHERE owner_id = ma_uid())"
    op.execute(f"CREATE POLICY ma_user_2 ON message FOR UPDATE USING ({access_id})")
    op.execute("CREATE POLICY ma_user_1 ON analysis_result FOR INSERT WITH CHECK (true)")
    op.execute(f"CREATE POLICY ma_user_2 ON analysis_result FOR UPDATE USING ({ACCESS})")
    op.execute(f"CREATE POLICY ma_user_3 ON analysis_result FOR DELETE USING ({ACCESS})")
