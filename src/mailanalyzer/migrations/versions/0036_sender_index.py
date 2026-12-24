"""Index for the question "mail from this address"

Known senders, contacts and the note on the first mail of an address compare
the sender in lower case; without the index each of them read the whole table.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-24 11:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index('ix_message_from_addr_lower', 'message', [sa.text('lower(from_addr)')])


def downgrade() -> None:
    op.drop_index('ix_message_from_addr_lower', table_name='message')
