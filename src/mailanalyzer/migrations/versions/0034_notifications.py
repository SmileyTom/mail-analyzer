"""Notifications: what a user is told about at once

* notification: the outbox – new mail that matched the user's rule, an unusual
  sign-in to the own account, a change to the account. Written by web and
  worker, sent by the worker, removed after a week.
* push_subscription: the browsers that receive web push for a user (address
  and keys encrypted with the installation's key).

Row-level security (Postgres): both belong to their owner.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-06 20:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0034'
down_revision = '0033'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('notification', 'push_subscription')


def upgrade() -> None:
    op.create_table(
        'notification',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('key', sa.String(96), nullable=False, unique=True),
        sa.Column('ref_id', sa.Integer(), nullable=True, index=True),
        sa.Column('data', sa.JSON(), nullable=True),
        sa.Column('urgent', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('state', sa.String(8), nullable=False, server_default='ready', index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('done', sa.JSON(), nullable=True),
        sa.Column('error', sa.String(255), nullable=True),
    )
    op.create_table(
        'push_subscription',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('endpoint_hash', sa.String(64), nullable=False, unique=True),
        sa.Column('endpoint', sa.Text(), nullable=False),
        sa.Column('p256dh', sa.Text(), nullable=False),
        sa.Column('auth', sa.Text(), nullable=False),
        sa.Column('label', sa.String(64), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_session', sa.String(16), nullable=False, server_default=''),
        sa.Column('last_ok_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fail_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_error', sa.String(255), nullable=True),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        for table in TABLES:
            op.execute(f"DROP POLICY IF EXISTS ma_{table}_own ON {table}")
    op.drop_table('push_subscription')
    op.drop_table('notification')
