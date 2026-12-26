"""Shuttle: what an online database of known malware says about a file

drop_file.scan: "" (not asked) | unknown | known | bad (the file is blocked).
drop_file.scan_bad, scan_total: how many programs call it malware, of how many.
drop_file.scan_at: when it was asked.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-26 22:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('drop_file', sa.Column('scan', sa.String(length=8), nullable=False, server_default=''))
    op.add_column('drop_file', sa.Column('scan_bad', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('drop_file', sa.Column('scan_total', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('drop_file', sa.Column('scan_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_drop_file_scan', 'drop_file', ['scan'])


def downgrade() -> None:
    op.drop_index('ix_drop_file_scan', table_name='drop_file')
    op.drop_column('drop_file', 'scan_at')
    op.drop_column('drop_file', 'scan_total')
    op.drop_column('drop_file', 'scan_bad')
    op.drop_column('drop_file', 'scan')
