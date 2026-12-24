"""Search function for word beginnings, phrases and exclusion

ma_search(query, patterns) replaces ma_fts (0016, 0018) in the app: it takes a
query in the syntax of to_tsquery, so a word can match by its beginning.
A word that the parser splits ("e-mail") must appear with all its parts;
checking their positions would make Postgres split the text of every
candidate again (2 s instead of 0.2 s for a common phrase). Phrases are
checked by ``patterns`` instead, regular expressions that all must match.

Like ma_fts it runs with the owner's rights, because row-level security would
keep the index from being used, and applies the user's access itself. ma_fts
stays for an app of the previous version on the same database.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-24 16:00:00
"""
from alembic import op


revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None

# must match the expression of ix_message_fts (and search.FTS_DOCUMENT)
DOCUMENT = ("coalesce(message.subject, '') || ' ' || coalesce(message.from_name, '') || ' ' || "
            "coalesce(message.from_addr, '') || ' ' || coalesce(message.to_addrs, '') || ' ' || "
            "coalesce(message.body_text, '')")


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    # current_setting('role') still names the caller's SET ROLE inside SECURITY DEFINER
    op.execute(f"""
        DO $$
        BEGIN
          EXECUTE format($f$
            CREATE OR REPLACE FUNCTION ma_search(q text, patterns text[] DEFAULT NULL) RETURNS SETOF integer
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS
            $body$ SELECT message.id FROM message
                   WHERE to_tsvector('simple', {DOCUMENT})
                         @@ replace(to_tsquery('simple', q)::text, ' <-> ', ' & ')::tsquery
                     AND (patterns IS NULL OR ({DOCUMENT}) ~ ALL (patterns))
                     AND (current_setting('role') <> 'ma_rls' OR message.id IN
                          (SELECT message_id FROM message_access WHERE owner_id = ma_uid())) $body$
          $f$, current_schema());
          REVOKE ALL ON FUNCTION ma_search(text, text[]) FROM PUBLIC;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ma_rls') THEN
            GRANT EXECUTE ON FUNCTION ma_search(text, text[]) TO ma_rls;
          END IF;
        END $$;
    """)


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("DROP FUNCTION IF EXISTS ma_search(text, text[])")
