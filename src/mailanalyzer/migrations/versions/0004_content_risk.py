"""indicators module: message.content_risk

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('message') as batch:
        batch.add_column(sa.Column('content_risk', sa.String(length=8), nullable=True))
        batch.create_index('ix_message_content_risk', ['content_risk'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('message') as batch:
        batch.drop_index('ix_message_content_risk')
        batch.drop_column('content_risk')
