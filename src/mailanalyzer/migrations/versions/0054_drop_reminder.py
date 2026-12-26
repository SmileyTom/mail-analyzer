"""Shuttle: a reminder before a transfer ends

drop_item.reminded_at: when its user was told that the files will soon be gone. Empty again
once the sender gives the transfer more time.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-26 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0054'
down_revision = '0053'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('drop_item', sa.Column('reminded_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('drop_item', 'reminded_at')
