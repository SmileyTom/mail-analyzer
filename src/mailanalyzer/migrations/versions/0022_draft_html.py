"""Formatted drafts

draft.body_html holds the formatted text of a draft written with the HTML
editor (already cleaned); draft.body stays the plain text. NULL = plain text.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-04 02:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('draft') as batch_op:
        batch_op.add_column(sa.Column('body_html', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('draft') as batch_op:
        batch_op.drop_column('body_html')
