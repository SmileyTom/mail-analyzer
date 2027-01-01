"""Protected subjects in the mail list

subject_box: per user and mail the protected subject of an encrypted mail (RFC 9788), sealed
with the user's ring key, so the mail list can show it without opening the mail. Only the
subject, never the text. ``state`` other than "ok" says why there is none (no inner subject,
another key, unsafe, error, too large, a try that never ended), so the list does not try the mail again on every view.

Row-level security (Postgres): the rows belong to their owner.

Revision ID: 0059
Revises: 0058
Create Date: 2027-01-01 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0059'
down_revision = '0058'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    op.create_table(
        'subject_box',
        sa.Column('owner_id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('box', sa.LargeBinary(), nullable=True),
        sa.Column('state', sa.String(8), nullable=False, server_default='ok'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    op.execute("ALTER TABLE subject_box ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY ma_subject_box_own ON subject_box FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("DROP POLICY IF EXISTS ma_subject_box_own ON subject_box")
    op.drop_table('subject_box')
