"""app login (auth_credential, auth_session) and compose/send (draft, outbox)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        'auth_credential',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('name', sa.String(64), nullable=False),
        sa.Column('data', sa.JSON(), nullable=True),
        sa.Column('pending', sa.Boolean(), nullable=False),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('last_used_at', TS, nullable=True),
    )
    op.create_index('ix_auth_credential_kind', 'auth_credential', ['kind'])
    op.create_table(
        'auth_session',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('last_seen_at', TS, nullable=False),
        sa.Column('auth_at', TS, nullable=True),
        sa.Column('flow', sa.JSON(), nullable=True),
        sa.Column('ip', sa.String(64), nullable=True),
        sa.Column('user_agent', sa.String(255), nullable=True),
        sa.Column('revoked_at', TS, nullable=True),
    )
    op.create_table(
        'draft',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('account_id', sa.String(64), nullable=False),
        sa.Column('identity', sa.String(512), nullable=False),
        sa.Column('to_addrs', sa.Text(), nullable=False),
        sa.Column('cc_addrs', sa.Text(), nullable=False),
        sa.Column('bcc_addrs', sa.Text(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('mode', sa.String(24), nullable=False),
        sa.Column('ref_message_id', sa.Integer(), sa.ForeignKey('message.id'), nullable=True),
        sa.Column('in_reply_to', sa.String(998), nullable=True),
        sa.Column('references', sa.Text(), nullable=True),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('updated_at', TS, nullable=False),
    )
    op.create_index('ix_draft_account_id', 'draft', ['account_id'])
    op.create_table(
        'draft_attachment',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('draft_id', sa.Integer(), sa.ForeignKey('draft.id'), nullable=False),
        sa.Column('filename', sa.String(255), nullable=False),
        sa.Column('content_type', sa.String(128), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', TS, nullable=False),
    )
    op.create_index('ix_draft_attachment_draft_id', 'draft_attachment', ['draft_id'])
    op.create_table(
        'outgoing',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('account_id', sa.String(64), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('draft_id', sa.Integer(), nullable=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id'), nullable=False),
        sa.Column('header_message_id', sa.String(998), nullable=True),
        sa.Column('envelope_from', sa.String(512), nullable=False),
        sa.Column('rcpt_to', sa.JSON(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=True),
        sa.Column('state', sa.String(16), nullable=False),
        sa.Column('send_after', TS, nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('smtp_response', sa.Text(), nullable=True),
        sa.Column('sent_at', TS, nullable=True),
        sa.Column('append_state', sa.String(16), nullable=False),
        sa.Column('append_error', sa.Text(), nullable=True),
        sa.Column('ref_message_id', sa.Integer(), nullable=True),
        sa.Column('ref_flag', sa.String(32), nullable=True),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('updated_at', TS, nullable=False),
    )
    for col in ('account_id', 'header_message_id', 'state', 'send_after', 'created_at'):
        op.create_index(f'ix_outgoing_{col}', 'outgoing', [col])


def downgrade() -> None:
    op.drop_table('outgoing')
    op.drop_table('draft_attachment')
    op.drop_table('draft')
    op.drop_table('auth_session')
    op.drop_table('auth_credential')
