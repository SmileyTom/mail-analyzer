"""Shuttle: small pictures of the files that are pictures

drop_file.has_thumb: a small JPEG of the file was made.
drop_file.has_view: so was a JPEG to show instead of a picture the browser cannot read.
The pictures themselves lie sealed in the directory of Shuttle, next to the pieces of the file.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-26 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('drop_file', sa.Column('has_thumb', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('drop_file', sa.Column('has_view', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('drop_file', 'has_view')
    op.drop_column('drop_file', 'has_thumb')
