"""MCP: access keys and call log

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01 22:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'api_token',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(64), nullable=False),
        sa.Column('token_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('prefix', sa.String(16), nullable=False),
        sa.Column('scope', sa.String(16), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('last_used_at', TS, nullable=True),
        sa.Column('expires_at', TS, nullable=True),
        sa.Column('revoked_at', TS, nullable=True),
    )
    op.create_index('ix_api_token_owner_id', 'api_token', ['owner_id'])
    op.create_table(
        'mcp_call',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('at', TS, nullable=False),
        sa.Column('caller', sa.String(64), nullable=False),
        sa.Column('token_id', sa.Integer(), nullable=True),
        sa.Column('tool', sa.String(64), nullable=False),
        sa.Column('arguments', sa.JSON(), nullable=True),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('result_count', sa.Integer(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('error', sa.String(500), nullable=True),
    )
    op.create_index('ix_mcp_call_at', 'mcp_call', ['at'])


def downgrade() -> None:
    op.drop_index('ix_mcp_call_at', 'mcp_call')
    op.drop_table('mcp_call')
    op.drop_index('ix_api_token_owner_id', 'api_token')
    op.drop_table('api_token')
