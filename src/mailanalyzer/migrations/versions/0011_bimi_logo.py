"""BIMI logos per sender domain

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'bimi_logo',
        sa.Column('domain', sa.String(255), primary_key=True),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('source', sa.String(8), nullable=True),
        sa.Column('sha256', sa.String(64), nullable=True),
        sa.Column('svg', sa.Text(), nullable=True),
        sa.Column('issuer', sa.String(255), nullable=True),
        sa.Column('expires_at', TS, nullable=True),
        sa.Column('record_domain', sa.String(255), nullable=True),
        sa.Column('checked_mode', sa.String(8), nullable=True),
        sa.Column('error', sa.String(255), nullable=True),
        sa.Column('fetched_at', TS, nullable=False),
    )
    op.create_index('ix_bimi_logo_sha256', 'bimi_logo', ['sha256'])


def downgrade() -> None:
    op.drop_index('ix_bimi_logo_sha256', 'bimi_logo')
    op.drop_table('bimi_logo')
