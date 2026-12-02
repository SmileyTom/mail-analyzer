"""AI second opinion, usage per day, pseudonymisation

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-02 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table('message') as batch:
        batch.add_column(sa.Column('ai_verdict', sa.String(16), nullable=True))
    with op.batch_alter_table('ai_provider') as batch:
        batch.add_column(sa.Column('pseudonymize', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'ai_opinion',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id'), nullable=False),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('provider', sa.String(160), nullable=False),
        sa.Column('verdict', sa.String(16), nullable=False),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('reasons', sa.JSON(), nullable=True),
        sa.Column('level', sa.String(8), nullable=False),
    )
    op.create_index('ix_ai_opinion_message_id', 'ai_opinion', ['message_id'])
    op.create_table(
        'ai_usage',
        sa.Column('day', sa.String(10), primary_key=True),
        sa.Column('provider_id', sa.Integer(), primary_key=True),
        sa.Column('requests', sa.Integer(), nullable=False),
        sa.Column('chars_in', sa.BigInteger(), nullable=False),
        sa.Column('chars_out', sa.BigInteger(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('ai_usage')
    op.drop_index('ix_ai_opinion_message_id', 'ai_opinion')
    op.drop_table('ai_opinion')
    with op.batch_alter_table('ai_provider') as batch:
        batch.drop_column('pseudonymize')
    with op.batch_alter_table('message') as batch:
        batch.drop_column('ai_verdict')
