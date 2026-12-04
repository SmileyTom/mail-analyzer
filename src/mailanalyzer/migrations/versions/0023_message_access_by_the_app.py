"""Row-level security: only the app grants access to a message

message_access decides which messages a user sees. Until now a statement
running for a user (role ma_rls) could insert a row for any message and then
read it; only the app's own checks prevented that. Now users may read and
delete their own rows, but inserting and changing them is the app's work
(models.grant runs that one statement as the system).

Only relevant if the app itself had a mistake; nothing changes for normal use.
On SQLite nothing happens.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-04 08:30:00
"""
from alembic import op


revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    # 0015 created ma_user_0 FOR ALL (read, insert, update, delete own rows)
    op.execute("DROP POLICY IF EXISTS ma_user_0 ON message_access")
    op.execute(f"CREATE POLICY ma_access_read ON message_access FOR SELECT USING ({OWN})")
    op.execute(f"CREATE POLICY ma_access_delete ON message_access FOR DELETE USING ({OWN})")


def downgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute("DROP POLICY IF EXISTS ma_access_read ON message_access")
    op.execute("DROP POLICY IF EXISTS ma_access_delete ON message_access")
    op.execute(f"CREATE POLICY ma_user_0 ON message_access FOR ALL USING ({OWN}) WITH CHECK ({OWN})")
