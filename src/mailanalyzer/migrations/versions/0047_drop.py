"""Files users hand each other ("Shuttle")

* drop_transfer: files one user hands to others, and until when.
* drop_file: one file of a transfer; its content lies outside the database in encrypted
  pieces, the wrapped key of the file is here.
* drop_item: what one user sees of a transfer – a row of their own for the sender and
  for each receiver.
* drop_log: a user's record of what happened to shared files.

Every row belongs to one user; what concerns several users is written by the app for each.

Row-level security (Postgres): the tables belong to their owner.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-25 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('drop_item', 'drop_log', 'drop_file', 'drop_transfer')


def upgrade() -> None:
    op.create_table(
        'drop_transfer',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('token', sa.String(32), nullable=False, unique=True),
        sa.Column('state', sa.String(8), nullable=False, server_default='building', index=True),
        sa.Column('recipients', sa.JSON(), nullable=False),
        sa.Column('note', sa.Text(), nullable=False, server_default=''),
        sa.Column('days', sa.Integer(), nullable=False, server_default='7'),
        sa.Column('mail_id', sa.String(998), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True, index=True),
    )
    op.create_table(
        'drop_file',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('transfer_id', sa.Integer(), sa.ForeignKey('drop_transfer.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('token', sa.String(32), nullable=False, unique=True),
        sa.Column('store_id', sa.String(32), nullable=False, unique=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('mime', sa.String(127), nullable=False, server_default='application/octet-stream'),
        sa.Column('size', sa.BigInteger(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=True),
        sa.Column('key_box', sa.Text(), nullable=False),
        sa.Column('chunk_size', sa.Integer(), nullable=False),
        sa.Column('chunks', sa.Integer(), nullable=False),
        sa.Column('received', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('state', sa.String(10), nullable=False, server_default='uploading'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'drop_item',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('transfer_id', sa.Integer(), sa.ForeignKey('drop_transfer.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('token', sa.String(32), nullable=False, index=True),
        sa.Column('mail_id', sa.String(998), nullable=True, index=True),
        sa.Column('role', sa.String(10), nullable=False),
        sa.Column('peer_id', sa.Integer(), nullable=True),
        sa.Column('peer_name', sa.String(120), nullable=False, server_default=''),
        sa.Column('summary', sa.JSON(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('hidden', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('first_loaded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'transfer_id', name='uq_drop_item_owner_transfer'),
    )
    op.create_table(
        'drop_log',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('what', sa.String(10), nullable=False),
        sa.Column('token', sa.String(32), nullable=False, server_default=''),
        sa.Column('file_name', sa.String(255), nullable=False, server_default=''),
        sa.Column('size', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('peer_name', sa.String(120), nullable=False, server_default=''),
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
