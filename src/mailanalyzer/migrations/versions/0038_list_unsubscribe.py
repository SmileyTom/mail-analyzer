"""Newsletters: which one a mail belongs to, and requests to unsubscribe

* message.list_key: newsletter or list of the mail (from List-Id, else the sender);
  the worker fills it in the background, for existing mail too.
* list_unsubscribe: the last request per newsletter, mailbox and user.

Row-level security (Postgres): the requests belong to their owner.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-24 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    op.add_column('message', sa.Column('list_key', sa.String(255), nullable=True))
    op.create_index('ix_message_list_key', 'message', ['list_key'])
    op.create_table(
        'list_unsubscribe',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('account_id', sa.String(64), nullable=False, index=True),
        sa.Column('list_key', sa.String(255), nullable=False),
        sa.Column('method', sa.String(16), nullable=False),
        sa.Column('target', sa.String(255), nullable=True),
        sa.Column('draft_id', sa.Integer(), nullable=True),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'account_id', 'list_key', name='uq_list_unsubscribe'),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    op.execute("ALTER TABLE list_unsubscribe ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY ma_list_unsubscribe_own ON list_unsubscribe FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    op.drop_table('list_unsubscribe')
    op.drop_index('ix_message_list_key', 'message')
    # not as a batch: SQLite would copy the table and lose the expression index of 0036
    op.drop_column('message', 'list_key')
