"""Shuttle from the editor: a draft knows how its files travel

draft.via: "" (as the user's setting says), "attach" or "shuttle" – chosen for this mail.
draft.drop_token: the transfer that holds the files of this draft that go by Shuttle.
draft.drop_days: the term chosen for them.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-26 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('draft', sa.Column('via', sa.String(length=8), nullable=False, server_default=''))
    op.add_column('draft', sa.Column('drop_token', sa.String(length=32), nullable=True))
    op.add_column('draft', sa.Column('drop_days', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('draft', 'drop_days')
    op.drop_column('draft', 'drop_token')
    op.drop_column('draft', 'via')
