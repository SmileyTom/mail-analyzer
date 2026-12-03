"""Row-level security: own role and installation settings

Second layer below the app's checks (see 0015). Statements that run for a
user (role ma_rls) may now
* update their own user row, but not its role or disabled flag, and only use up
  (never set) their invitation,
* change installation settings only if they are an admin – except the keys
  the app writes for every user (their mailboxes' special folders, retry
  requests, backup requests, the configuration version).

Only relevant if the app itself had a mistake; nothing changes for normal use.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-03 23:40:00
"""
from alembic import op


revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None

# keys any user's requests write (see actions.SPECIAL_PREFIX, worker_control.RETRY_PREFIX,
# backup.REQUEST_KEY, appconfig.VERSION_KEY); everything else needs an admin
USER_KEYS = ("key LIKE 'special:%' OR key LIKE 'retry:%' OR key = 'backup:request' "
             "OR key = 'config_version'")


def _functions() -> None:
    # SECURITY DEFINER: reads app_user without its own policy (no recursion)
    op.execute("""
        DO $$
        BEGIN
          EXECUTE format($f$
            CREATE OR REPLACE FUNCTION ma_user_row(uid integer)
            RETURNS TABLE (role varchar, disabled_at timestamptz, invite_hash varchar)
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS
            $body$ SELECT role, disabled_at, invite_hash FROM app_user WHERE id = uid $body$
          $f$, current_schema());
          EXECUTE format($f$
            CREATE OR REPLACE FUNCTION ma_is_admin() RETURNS boolean
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS
            $body$ SELECT coalesce((SELECT role = 'admin' AND disabled_at IS NULL FROM app_user
                                    WHERE id = ma_uid()), false) $body$
          $f$, current_schema());
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ma_rls') THEN
            EXECUTE 'GRANT EXECUTE ON FUNCTION ma_user_row(integer) TO ma_rls';
            EXECUTE 'GRANT EXECUTE ON FUNCTION ma_is_admin() TO ma_rls';
          END IF;
        END $$;
    """)


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    _functions()
    # app_user: 0015 created ma_user_0 (SELECT) and ma_user_1 (UPDATE)
    op.execute("DROP POLICY IF EXISTS ma_user_1 ON app_user")
    op.execute("""
        CREATE POLICY ma_user_1 ON app_user FOR UPDATE USING (id = ma_uid())
        WITH CHECK (id = ma_uid() AND EXISTS (
            SELECT 1 FROM ma_user_row(ma_uid()) r
            WHERE r.role IS NOT DISTINCT FROM app_user.role
              AND r.disabled_at IS NOT DISTINCT FROM app_user.disabled_at
              AND (app_user.invite_hash IS NULL OR r.invite_hash IS NOT DISTINCT FROM app_user.invite_hash)))
    """)
    op.execute("ALTER TABLE setting ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY ma_setting_read ON setting FOR SELECT USING (true)")
    op.execute(f"CREATE POLICY ma_setting_insert ON setting FOR INSERT WITH CHECK (ma_is_admin() OR {USER_KEYS})")
    op.execute(f"CREATE POLICY ma_setting_update ON setting FOR UPDATE USING (ma_is_admin() OR {USER_KEYS}) "
               f"WITH CHECK (ma_is_admin() OR {USER_KEYS})")
    op.execute(f"CREATE POLICY ma_setting_delete ON setting FOR DELETE USING (ma_is_admin() OR {USER_KEYS})")


def downgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    for name in ("ma_setting_read", "ma_setting_insert", "ma_setting_update", "ma_setting_delete"):
        op.execute(f"DROP POLICY IF EXISTS {name} ON setting")
    op.execute("ALTER TABLE setting DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS ma_user_1 ON app_user")
    op.execute("CREATE POLICY ma_user_1 ON app_user FOR UPDATE USING (id = ma_uid()) WITH CHECK (id = ma_uid())")
    op.execute("DROP FUNCTION IF EXISTS ma_is_admin()")
    op.execute("DROP FUNCTION IF EXISTS ma_user_row(integer)")
