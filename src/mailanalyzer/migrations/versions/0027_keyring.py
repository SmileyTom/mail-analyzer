"""OpenPGP keys of the users

* keyring: per user the key-ring key, wrapped with the app key (protection
  "standard") or only with the user's own secrets (protection "strict").
* user_key: a user's OpenPGP keys and S/MIME certificates (kind); the private part is encrypted with the
  key-ring key.
* key_directory: the public keys of the users' addresses, readable by every
  user so app users can write to each other encrypted; written by the system.
* decrypted_text: decrypted subject and text of encrypted mail, per user,
  only when the admin switched on "store decrypted text for search" (and
  never for keys under strict protection).
* draft.crypto: encrypt this mail – auto (when every recipient has a key),
  encrypt, sign (signed only) or off.
* auth_session.key_box: the key-ring key of a session in "strict" mode,
  sealed with a key derived from the cookie token (the database alone cannot
  open it).

Row-level security (Postgres): keyring, user_key and decrypted_text belong to their owner;
key_directory can be read by every user and changed by the system only.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-04 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    op.create_table(
        'keyring',
        sa.Column('owner_id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('mode', sa.String(8), nullable=False, server_default='standard'),
        sa.Column('std_box', sa.Text(), nullable=True),
        sa.Column('wraps', sa.JSON(), nullable=True),
        sa.Column('prf_salt', sa.String(64), nullable=True),
        sa.Column('escrow_pub', sa.String(64), nullable=True),
        sa.Column('escrow_box', sa.Text(), nullable=True),
        sa.Column('recovery_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'user_key',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('address', sa.String(320), nullable=False, index=True),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('algorithm', sa.String(32), nullable=False, server_default=''),
        sa.Column('public_data', sa.LargeBinary(), nullable=False),
        sa.Column('secret_box', sa.LargeBinary(), nullable=False),
        sa.Column('source', sa.String(16), nullable=False, server_default='generated'),
        sa.Column('kind', sa.String(8), nullable=False, server_default='pgp'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True, index=True),
        sa.UniqueConstraint('owner_id', 'fingerprint'),
    )
    op.create_table(
        'key_directory',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('address', sa.String(320), nullable=False, index=True),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('public_data', sa.LargeBinary(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('address', 'fingerprint'),
    )
    op.create_table(
        'decrypted_text',
        sa.Column('owner_id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('subject', sa.Text(), nullable=True),
        sa.Column('body_text', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    with op.batch_alter_table('auth_session') as batch_op:
        batch_op.add_column(sa.Column('key_box', sa.Text(), nullable=True))
    with op.batch_alter_table('draft') as batch_op:
        batch_op.add_column(sa.Column('crypto', sa.String(8), nullable=False, server_default='auto'))
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in ('keyring', 'user_key', 'decrypted_text'):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")
    op.execute("ALTER TABLE key_directory ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY ma_key_directory_read ON key_directory FOR SELECT USING (true)")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("DROP POLICY IF EXISTS ma_key_directory_read ON key_directory")
        for table in ('keyring', 'user_key', 'decrypted_text'):
            op.execute(f"DROP POLICY IF EXISTS ma_{table}_own ON {table}")
    with op.batch_alter_table('draft') as batch_op:
        batch_op.drop_column('crypto')
    with op.batch_alter_table('auth_session') as batch_op:
        batch_op.drop_column('key_box')
    op.drop_table('decrypted_text')
    op.drop_table('key_directory')
    op.drop_table('user_key')
    op.drop_table('keyring')
