"""accounts and secrets managed in the app (phase 6c)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-01 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'account_config',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('imap_secret', sa.Text(), nullable=True),
        sa.Column('smtp_secret', sa.Text(), nullable=True),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('updated_at', TS, nullable=False),
    )
    op.create_index('ix_account_config_owner_id', 'account_config', ['owner_id'])


def downgrade() -> None:
    op.drop_index('ix_account_config_owner_id', 'account_config')
    op.drop_table('account_config')
