"""Shuttle: files can lie in a WebDAV store, the directory keeps the newest ones

drop_file.place: local (the directory only) | both (also in the WebDAV store) | remote (only there);
drop_file.read_at: when the file was last fetched – what was not fetched for longest leaves the
directory first.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-25 22:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('drop_file', sa.Column('place', sa.String(8), nullable=False, server_default='local'))
    op.add_column('drop_file', sa.Column('read_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_drop_file_place', 'drop_file', ['place'])


def downgrade() -> None:
    op.drop_index('ix_drop_file_place', table_name='drop_file')
    with op.batch_alter_table('drop_file') as t:
        t.drop_column('read_at')
        t.drop_column('place')
