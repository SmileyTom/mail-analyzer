"""Login through Home Assistant

* ha_link: a Home Assistant user id (opaque text) linked to a user of this
  app. Only an admin creates links; users are never created from a link.
* ha_login_nonce: the nonce of every login token already used, until the
  token could not be valid any more anyway (no replay, also across several
  web workers).
* auth_session.via: how a session was logged in ("ha" = through Home
  Assistant). Such a session is never "fresh" for the re-login before
  sensitive actions; that needs the user's own factors.

Row-level security (Postgres): links are read and changed by admins only;
the login itself runs before anybody is logged in (system context). Nonces
are system data only – the restricted role has no policy and sees nothing.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-04 21:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'ha_link',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('ha_user_id', sa.String(128), nullable=False, unique=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('app_user.id', ondelete='CASCADE'),
                  nullable=False, index=True),
        sa.Column('note', sa.String(64), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'ha_login_nonce',
        sa.Column('nonce', sa.String(128), primary_key=True),
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False, index=True),
    )
    with op.batch_alter_table('auth_session') as batch_op:
        batch_op.add_column(sa.Column('via', sa.String(16), nullable=True))
    if op.get_bind().dialect.name != 'postgresql':
        return
    # ma_is_admin() comes from 0021; the grants on new tables from the default privileges of 0015
    op.execute("ALTER TABLE ha_link ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY ma_ha_link_admin ON ha_link FOR ALL USING (ma_is_admin()) "
               "WITH CHECK (ma_is_admin())")
    op.execute("ALTER TABLE ha_login_nonce ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("DROP POLICY IF EXISTS ma_ha_link_admin ON ha_link")
    with op.batch_alter_table('auth_session') as batch_op:
        batch_op.drop_column('via')
    op.drop_table('ha_login_nonce')
    op.drop_table('ha_link')
