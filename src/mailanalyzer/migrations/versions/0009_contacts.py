"""address book: contacts with expected authentication

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'contact',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(256), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('updated_at', TS, nullable=False),
    )
    op.create_index('ix_contact_owner_id', 'contact', ['owner_id'])
    op.create_table(
        'contact_address',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=False),
        sa.Column('address', sa.String(512), nullable=False, unique=True),
        sa.Column('label', sa.String(64), nullable=True),
        sa.Column('expect_mode', sa.String(16), nullable=False),
        sa.Column('expect_dmarc', sa.String(16), nullable=True),
        sa.Column('expect_dkim', sa.JSON(), nullable=True),
        sa.Column('expect_spf', sa.String(255), nullable=True),
        sa.Column('learned_from_message_id', sa.Integer(), nullable=True),
        sa.Column('learned_at', TS, nullable=True),
        sa.Column('last_seen_at', TS, nullable=True),
        sa.Column('last_result', sa.String(16), nullable=True),
        sa.Column('deviation_count', sa.Integer(), nullable=False),
    )
    op.create_index('ix_contact_address_contact_id', 'contact_address', ['contact_id'])
    with op.batch_alter_table('message') as batch:
        batch.add_column(sa.Column('contact_check', sa.String(16), nullable=True))
        batch.create_index('ix_message_contact_check', ['contact_check'])


def downgrade() -> None:
    with op.batch_alter_table('message') as batch:
        batch.drop_index('ix_message_contact_check')
        batch.drop_column('contact_check')
    op.drop_index('ix_contact_address_contact_id', 'contact_address')
    op.drop_table('contact_address')
    op.drop_index('ix_contact_owner_id', 'contact')
    op.drop_table('contact')
