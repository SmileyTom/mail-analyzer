"""AI providers for the in-app assistant

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-02 09:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ai_provider',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('name', sa.String(64), nullable=False),
        sa.Column('base_url', sa.String(512), nullable=True),
        sa.Column('model', sa.String(128), nullable=False),
        sa.Column('api_key', sa.Text(), nullable=True),
        sa.Column('level', sa.String(8), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_ai_provider_owner_id', 'ai_provider', ['owner_id'])


def downgrade() -> None:
    op.drop_index('ix_ai_provider_owner_id', 'ai_provider')
    op.drop_table('ai_provider')
