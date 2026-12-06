"""Sign-in history, daily counts and alerts for the admins

* login_event: one row per sign-in or failed attempt – country and network
  (looked up locally, geoip.py), coarse kind of device, how unusual it was for
  the user (risk 0–2 with the signals), the answer to "was it you?". Rows of
  user names nobody has carry no owner.
* login_daily: counts per day, user, result, network and country – the charts
  keep them longer than the single events.
* security_alert: what the admins should know (unusual or refused sign-ins,
  "that was not me", many attacks, health problems), one row per cause.

Row-level security (Postgres): login_event and login_daily belong to their
owner (rows without one only the system sees); security_alert only admins.

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-06 01:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    op.create_table(
        'login_event',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=True, index=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('outcome', sa.String(16), nullable=False),
        sa.Column('factor', sa.String(16), nullable=False, server_default=''),
        sa.Column('via', sa.String(8), nullable=False, server_default=''),
        sa.Column('ip', sa.String(64), nullable=False, server_default=''),
        sa.Column('ip_kind', sa.String(8), nullable=False, server_default=''),
        sa.Column('country', sa.String(2), nullable=False, server_default=''),
        sa.Column('asn', sa.Integer(), nullable=True),
        sa.Column('asn_org', sa.String(128), nullable=False, server_default=''),
        sa.Column('net', sa.String(8), nullable=False, server_default=''),
        sa.Column('device', sa.String(48), nullable=False, server_default=''),
        sa.Column('risk', sa.SmallInteger(), nullable=False, server_default='0'),
        sa.Column('reasons', sa.JSON(), nullable=True),
        sa.Column('ai', sa.JSON(), nullable=True),
        sa.Column('session', sa.String(16), nullable=False, server_default='', index=True),
        sa.Column('ask', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('confirmed', sa.String(4), nullable=True),
        sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'login_daily',
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), primary_key=True, autoincrement=False, server_default='0'),
        sa.Column('outcome', sa.String(16), primary_key=True),
        sa.Column('net', sa.String(8), primary_key=True, server_default=''),
        sa.Column('country', sa.String(2), primary_key=True, server_default=''),
        sa.Column('count', sa.Integer(), nullable=False, server_default='0'),
    )
    op.create_table(
        'security_alert',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('key', sa.String(96), nullable=False, unique=True),
        sa.Column('kind', sa.String(32), nullable=False, index=True),
        sa.Column('severity', sa.String(8), nullable=False, server_default='warn'),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('event_id', sa.Integer(), nullable=True),
        sa.Column('data', sa.JSON(), nullable=True),
        sa.Column('count', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('seen_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('send_error', sa.String(255), nullable=True),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015; ma_is_admin() from 0021
    for table in ('login_event', 'login_daily'):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")
    op.execute("ALTER TABLE security_alert ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY ma_security_alert_admin ON security_alert FOR ALL USING (ma_is_admin()) "
               "WITH CHECK (ma_is_admin())")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("DROP POLICY IF EXISTS ma_security_alert_admin ON security_alert")
        for table in ('login_event', 'login_daily'):
            op.execute(f"DROP POLICY IF EXISTS ma_{table}_own ON {table}")
    op.drop_table('security_alert')
    op.drop_table('login_daily')
    op.drop_table('login_event')
