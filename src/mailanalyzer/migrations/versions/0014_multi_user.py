"""Several users: app_user, owner columns, message access, per-user state and settings

Everything that exists belongs to user 1 (the admin). The old per-user
columns message.contact_check / ai_verdict are copied to message_user_state
and dropped in a later revision (kept here so a downgrade loses nothing).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-03 17:18:00
"""
import os

from alembic import op
import sqlalchemy as sa


revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
OWNED_NEW = ('account', 'tag', 'saved_search', 'auth_credential', 'contact_address',
             'mcp_call', 'ai_opinion')
OWNED_RESERVED = ('account_config', 'contact', 'api_token', 'ai_provider')   # owner_id exists since 0007-0012
MOVED_SETTINGS = ('ui', 'account_colors', 'auth_user_handle', 'auth_reg_challenge')
COPIED_SETTINGS = ('mcp', 'ai_limits')   # system part stays, the user's part is copied
SQLITE_UQ = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def _drop_unique(table: str, column: str) -> None:
    """The old single-column UNIQUE was created without a name."""
    if op.get_bind().dialect.name == 'sqlite':
        with op.batch_alter_table(table, naming_convention=SQLITE_UQ) as batch:
            batch.drop_constraint(f'uq_{table}_{column}', type_='unique')
    else:
        op.drop_constraint(f'{table}_{column}_key', table, type_='unique')


def upgrade() -> None:
    op.create_table(
        'app_user',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('username', sa.String(64), nullable=False, unique=True),
        sa.Column('display_name', sa.String(128), nullable=False, server_default=''),
        sa.Column('role', sa.String(8), nullable=False, server_default='user'),
        sa.Column('created_at', TS, nullable=False),
        sa.Column('last_login_at', TS, nullable=True),
        sa.Column('disabled_at', TS, nullable=True),
        sa.Column('invite_hash', sa.String(64), nullable=True, unique=True),
        sa.Column('invite_expires_at', TS, nullable=True),
    )
    admin = (os.environ.get('MA_AUTH_USER') or 'admin').strip().lower()[:64] or 'admin'
    op.get_bind().execute(sa.text(
        "INSERT INTO app_user (id, username, display_name, role, created_at) "
        "VALUES (1, :u, '', 'admin', CURRENT_TIMESTAMP)"), {"u": admin})
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("SELECT setval(pg_get_serial_sequence('app_user', 'id'), 1)")

    for table in OWNED_NEW:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column('owner_id', sa.Integer(), nullable=False, server_default='1'))
        op.create_index(f'ix_{table}_owner_id', table, ['owner_id'])
    for table in OWNED_RESERVED:
        op.execute(f"UPDATE {table} SET owner_id = 1 WHERE owner_id IS NULL")
    for table in ('event', 'auth_session'):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column('owner_id', sa.Integer(), nullable=True))
        op.create_index(f'ix_{table}_owner_id', table, ['owner_id'])
    op.execute("UPDATE event SET owner_id = 1 WHERE account_id IS NULL")
    op.execute("UPDATE auth_session SET owner_id = 1 WHERE auth_at IS NOT NULL")
    with op.batch_alter_table('ai_provider') as batch:
        batch.add_column(sa.Column('shared', sa.Boolean(), nullable=False, server_default=sa.false()))

    _drop_unique('tag', 'name')
    _drop_unique('contact_address', 'address')
    with op.batch_alter_table('tag') as batch:
        batch.create_unique_constraint('uq_tag_owner_name', ['owner_id', 'name'])
    with op.batch_alter_table('contact_address') as batch:
        batch.create_unique_constraint('uq_contact_address_owner_address', ['owner_id', 'address'])

    op.create_table(
        'message_access',
        sa.Column('owner_id', sa.Integer(), primary_key=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id'), primary_key=True),
    )
    op.create_index('ix_message_access_message_id', 'message_access', ['message_id'])
    op.execute("INSERT INTO message_access (owner_id, message_id) SELECT 1, id FROM message")

    op.create_table(
        'message_user_state',
        sa.Column('owner_id', sa.Integer(), primary_key=True),
        sa.Column('message_id', sa.Integer(), sa.ForeignKey('message.id'), primary_key=True),
        sa.Column('contact_check', sa.String(16), nullable=True),
        sa.Column('ai_verdict', sa.String(16), nullable=True),
    )
    op.create_index('ix_message_user_state_message_id', 'message_user_state', ['message_id'])
    op.create_index('ix_message_user_state_contact_check', 'message_user_state', ['contact_check'])
    op.execute("INSERT INTO message_user_state (owner_id, message_id, contact_check, ai_verdict) "
               "SELECT 1, id, contact_check, ai_verdict FROM message "
               "WHERE contact_check IS NOT NULL OR ai_verdict IS NOT NULL")

    op.create_table(
        'user_setting',
        sa.Column('owner_id', sa.Integer(), primary_key=True),
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('value', sa.JSON(), nullable=True),
        sa.Column('updated_at', TS, nullable=False),
    )
    keys = ", ".join(f"'{k}'" for k in MOVED_SETTINGS + COPIED_SETTINGS)
    op.execute("INSERT INTO user_setting (owner_id, key, value, updated_at) "
               f"SELECT 1, key, value, updated_at FROM setting WHERE key IN ({keys})")
    moved = ", ".join(f"'{k}'" for k in MOVED_SETTINGS)
    op.execute(f"DELETE FROM setting WHERE key IN ({moved})")

    op.create_table(
        'ai_usage_new',
        sa.Column('day', sa.String(10), primary_key=True),
        sa.Column('provider_id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), primary_key=True),
        sa.Column('requests', sa.Integer(), nullable=False),
        sa.Column('chars_in', sa.BigInteger(), nullable=False),
        sa.Column('chars_out', sa.BigInteger(), nullable=False),
    )
    op.execute("INSERT INTO ai_usage_new (day, provider_id, owner_id, requests, chars_in, chars_out) "
               "SELECT day, provider_id, 1, requests, chars_in, chars_out FROM ai_usage")
    op.drop_table('ai_usage')
    op.rename_table('ai_usage_new', 'ai_usage')


def downgrade() -> None:
    op.create_table(
        'ai_usage_old',
        sa.Column('day', sa.String(10), primary_key=True),
        sa.Column('provider_id', sa.Integer(), primary_key=True),
        sa.Column('requests', sa.Integer(), nullable=False),
        sa.Column('chars_in', sa.BigInteger(), nullable=False),
        sa.Column('chars_out', sa.BigInteger(), nullable=False),
    )
    op.execute("INSERT INTO ai_usage_old (day, provider_id, requests, chars_in, chars_out) "
               "SELECT day, provider_id, SUM(requests), SUM(chars_in), SUM(chars_out) FROM ai_usage "
               "GROUP BY day, provider_id")
    op.drop_table('ai_usage')
    op.rename_table('ai_usage_old', 'ai_usage')
    moved = ", ".join(f"'{k}'" for k in MOVED_SETTINGS)
    op.execute("INSERT INTO setting (key, value, updated_at) SELECT key, value, updated_at "
               f"FROM user_setting WHERE owner_id = 1 AND key IN ({moved})")
    op.drop_table('user_setting')
    op.drop_index('ix_message_user_state_contact_check', 'message_user_state')
    op.drop_index('ix_message_user_state_message_id', 'message_user_state')
    op.drop_table('message_user_state')
    op.drop_index('ix_message_access_message_id', 'message_access')
    op.drop_table('message_access')
    with op.batch_alter_table('contact_address') as batch:
        batch.drop_constraint('uq_contact_address_owner_address', type_='unique')
        batch.create_unique_constraint('contact_address_address_key', ['address'])
    with op.batch_alter_table('tag') as batch:
        batch.drop_constraint('uq_tag_owner_name', type_='unique')
        batch.create_unique_constraint('tag_name_key', ['name'])
    with op.batch_alter_table('ai_provider') as batch:
        batch.drop_column('shared')
    for table in ('event', 'auth_session') + OWNED_NEW:
        op.drop_index(f'ix_{table}_owner_id', table)
        with op.batch_alter_table(table) as batch:
            batch.drop_column('owner_id')
    op.drop_table('app_user')
