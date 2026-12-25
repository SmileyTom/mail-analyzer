"""Address book: photos of contacts and the imports that can be taken back

* contact_photo: the photo of a contact (at most 512 × 512 and a small one for lists).
* contact.photo_sha: set while a contact has a photo, so that lists know without looking.
* contact_import: one import and what it takes to undo it.

Row-level security (Postgres): both tables belong to their owner.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-25 16:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0042'
down_revision = '0041'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('contact_photo', 'contact_import')


def upgrade() -> None:
    op.add_column('contact', sa.Column('photo_sha', sa.String(64), nullable=True))
    op.create_table(
        'contact_photo',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('sha256', sa.String(64), nullable=False, index=True),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('thumb', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'contact_import',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('filename', sa.String(255), nullable=False, server_default=''),
        sa.Column('stats', sa.JSON(), nullable=True),
        sa.Column('undo', sa.JSON(), nullable=True),
        sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
    with op.batch_alter_table('contact') as t:
        t.drop_column('photo_sha')
