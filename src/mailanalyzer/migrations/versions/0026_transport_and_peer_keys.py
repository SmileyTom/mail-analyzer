"""Transport security per domain and OpenPGP keys from the Web Key Directory

Two caches of public facts, filled by the background checks (netchecks.py):

* domain_transport – MTA-STS, DANE and TLS-RPT of a mail domain;
* peer_key – the OpenPGP key a domain publishes for an address (WKD).

Both are shared by every user like bimi_logo. With row-level security users
may read them; only the system (the background checks) writes.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-04 20:30:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
TABLES = ('domain_transport', 'peer_key')


def upgrade() -> None:
    op.create_table(
        'domain_transport',
        sa.Column('domain', sa.String(255), primary_key=True),
        sa.Column('mta_sts', sa.String(16), nullable=True),
        sa.Column('dane', sa.String(16), nullable=True),
        sa.Column('tls_rpt', sa.String(16), nullable=True),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('checks', sa.String(64), nullable=True),
        sa.Column('checked_at', TS, nullable=False),
    )
    op.create_table(
        'peer_key',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('address', sa.String(320), nullable=False),
        sa.Column('source', sa.String(16), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=True),
        sa.Column('key_data', sa.LargeBinary(), nullable=True),
        sa.Column('error', sa.String(255), nullable=True),
        sa.Column('first_seen_at', TS, nullable=False),
        sa.Column('fetched_at', TS, nullable=False),
        sa.UniqueConstraint('address', 'source'),
    )
    op.create_index('ix_peer_key_address', 'peer_key', ['address'])
    if op.get_bind().dialect.name != 'postgresql':
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_read ON {table} FOR SELECT USING (true)")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        for table in TABLES:
            op.execute(f"DROP POLICY IF EXISTS ma_read ON {table}")
    op.drop_index('ix_peer_key_address', 'peer_key')
    op.drop_table('peer_key')
    op.drop_table('domain_transport')
