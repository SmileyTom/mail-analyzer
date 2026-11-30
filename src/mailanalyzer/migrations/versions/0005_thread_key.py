"""conversations: message.thread_key

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30 17:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Filled for existing messages by the worker in the background (threads.backfill).
    with op.batch_alter_table('message') as batch:
        batch.add_column(sa.Column('thread_key', sa.String(length=40), nullable=True))
        batch.create_index('ix_message_thread_key', ['thread_key'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('message') as batch:
        batch.drop_index('ix_message_thread_key')
        batch.drop_column('thread_key')
