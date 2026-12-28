"""Sharing contacts: the receiver decides whether tags of the other user come along

share_link.take_tags: on by default (as before); switched off, a contact shared "with tags"
arrives without them (review 8b, H8-07).

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-28 19:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0058'
down_revision = '0057'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('share_link', sa.Column('take_tags', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column('share_link', 'take_tags')
