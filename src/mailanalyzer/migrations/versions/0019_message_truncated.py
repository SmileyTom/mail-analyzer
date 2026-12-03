"""Mails stored with their headers only

Mails above an account's max_message_mb are kept with their headers and a
note (the full mail stays on the server). message.truncated marks them, so
the analysis does not report a failed DKIM check for the missing body and
the backup manifest says the archived file is not the whole mail.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-03 18:55:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.add_column(sa.Column('truncated', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.drop_column('truncated')
