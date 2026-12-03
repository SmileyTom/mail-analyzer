"""Several users, second layer: Postgres row-level security

The app filters every ORM query per user (models._limit_to_user). These
policies make the database enforce the same rules, so a forgotten filter, raw
SQL or a bug in the filter still cannot reach another user's rows.

How it works:
* ``ma_rls`` is a role without login and without BYPASSRLS. Statements that
  run for a user switch to it and set ``app.user_id`` (db.py); system context
  (worker, sync, backup, admin totals, ``all_users``) and migrations run as the
  database owner, which the policies do not apply to.
* Under ``ma_rls`` without a user nothing is visible – a mistake fails closed.
* Only on Postgres. A database user that may not create roles keeps working
  without this layer (a notice in the log).
* A safety net for mistakes in the app's own filtering, not a defence against
  SQL injection: the role is switched with SET ROLE, which arbitrary SQL could
  undo (RESET ROLE). A full separation would need its own login user.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-03 17:34:00
"""
from alembic import op


revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None

ROLE = "ma_rls"
UID = "ma_uid()"
OWN = f"owner_id = {UID}"
OWN_ACCOUNTS = f"(SELECT id FROM account WHERE owner_id = {UID})"
IN_OWN_ACCOUNTS = f"account_id IN {OWN_ACCOUNTS}"

OWNED = ('account', 'account_config', 'tag', 'saved_search', 'auth_credential', 'auth_session', 'contact',
         'contact_address', 'api_token', 'mcp_call', 'ai_opinion', 'ai_usage', 'message_access',
         'message_user_state', 'user_setting')
BY_ACCOUNT = ('folder', 'sync_run', 'action', 'backup_state', 'draft', 'outgoing')


def _access(column: str) -> str:
    # IN (not EXISTS): planned as one hashed subplan instead of a lookup per row
    return f"{column} IN (SELECT message_id FROM message_access WHERE owner_id = {UID})"


# table -> [(command, USING, WITH CHECK)]. A command without a policy is refused.
POLICIES: dict[str, list[tuple[str, str | None, str | None]]] = {
    **{t: [("ALL", OWN, OWN)] for t in OWNED},
    **{t: [("ALL", IN_OWN_ACCOUNTS, IN_OWN_ACCOUNTS)] for t in BY_ACCOUNT},
    "app_user": [("SELECT", f"id = {UID}", None), ("UPDATE", f"id = {UID}", f"id = {UID}")],
    # shared providers can be used by everybody, changed only by their owner
    "ai_provider": [("SELECT", f"{OWN} OR shared", None), ("INSERT", None, OWN),
                    ("UPDATE", OWN, OWN), ("DELETE", OWN, None)],
    # mail content: visible through message_access; deleting content is system work
    "message": [("SELECT", _access("id"), None), ("INSERT", None, "true"),
                ("UPDATE", _access("id"), None)],
    "analysis_result": [("SELECT", _access("message_id"), None), ("INSERT", None, "true"),
                        ("UPDATE", _access("message_id"), None),
                        ("DELETE", _access("message_id"), None)],
    "location": [("ALL", f"folder_id IN (SELECT id FROM folder WHERE {IN_OWN_ACCOUNTS})",
                  f"folder_id IN (SELECT id FROM folder WHERE {IN_OWN_ACCOUNTS})")],
    "event": [("ALL", f"{IN_OWN_ACCOUNTS} OR (account_id IS NULL AND {OWN})",
               f"{IN_OWN_ACCOUNTS} OR (account_id IS NULL AND {OWN})")],
    "message_tag": [("ALL", f"tag_id IN (SELECT id FROM tag WHERE {OWN})",
                     f"tag_id IN (SELECT id FROM tag WHERE {OWN})")],
    "draft_attachment": [("ALL", f"draft_id IN (SELECT id FROM draft WHERE {IN_OWN_ACCOUNTS})",
                          f"draft_id IN (SELECT id FROM draft WHERE {IN_OWN_ACCOUNTS})")],
}


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    # the role is cluster-wide: create it once, tolerate a database user without CREATEROLE
    op.execute(f"""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
            CREATE ROLE {ROLE} NOLOGIN NOSUPERUSER NOBYPASSRLS;
          END IF;
          EXECUTE format('GRANT {ROLE} TO %I', current_user);
        EXCEPTION WHEN insufficient_privilege THEN
          RAISE NOTICE 'mail-analyzer: no permission to create role {ROLE} – row-level security stays off';
        END $$;
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION ma_uid() RETURNS integer LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.user_id', true), '')::integer $$
    """)
    op.execute(f"""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO {ROLE}', current_schema());
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO {ROLE}',
                           current_schema());
            EXECUTE format('GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA %I TO {ROLE}',
                           current_schema());
            EXECUTE format('GRANT EXECUTE ON FUNCTION ma_uid() TO {ROLE}');
            -- tables of later versions
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE '
                           'ON TABLES TO {ROLE}', current_schema());
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT USAGE, SELECT, UPDATE '
                           'ON SEQUENCES TO {ROLE}', current_schema());
          END IF;
        END $$;
    """)
    for table, rules in POLICIES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        for i, (cmd, using, check) in enumerate(rules):
            sql = f"CREATE POLICY ma_user_{i} ON {table} FOR {cmd}"
            if using:
                sql += f" USING ({using})"
            if check:
                sql += f" WITH CHECK ({check})"
            op.execute(sql)
    # message_access was filled in one go by 0014: give the planner its statistics now
    # (autovacuum would do it later; until then the policies' subqueries are planned blind)
    op.execute("ANALYZE message_access")
    op.execute("ANALYZE message_user_state")


def downgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    for table, rules in POLICIES.items():
        for i in range(len(rules)):
            op.execute(f"DROP POLICY IF EXISTS ma_user_{i} ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS ma_uid()")
