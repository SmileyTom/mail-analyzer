"""Full-text search under row-level security

Under the policies of 0015 Postgres may not use the full-text index: the
search condition (to_tsvector) is not "leakproof", so it has to be checked
after the policies, row by row – 15 seconds instead of 80 ms on 87,000 mails.

ma_fts(query) runs the index search with the owner's rights and returns only
the ids of matching messages. The app's query then limits them to the user as
always (ORM filter and policies), so nobody learns more than before.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-03 17:37:00
"""
from alembic import op


revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None

# must match the expression of ix_message_fts (and search.FTS_DOCUMENT)
DOCUMENT = ("coalesce(message.subject, '') || ' ' || coalesce(message.from_name, '') || ' ' || "
            "coalesce(message.from_addr, '') || ' ' || coalesce(message.to_addrs, '') || ' ' || "
            "coalesce(message.body_text, '')")


def upgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute(f"""
        DO $$
        BEGIN
          EXECUTE format($f$
            CREATE OR REPLACE FUNCTION ma_fts(q text) RETURNS SETOF integer
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS
            $body$ SELECT message.id FROM message
                   WHERE to_tsvector('simple', {DOCUMENT}) @@ websearch_to_tsquery('simple', q) $body$
          $f$, current_schema());
          REVOKE ALL ON FUNCTION ma_fts(text) FROM PUBLIC;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ma_rls') THEN
            GRANT EXECUTE ON FUNCTION ma_fts(text) TO ma_rls;
          END IF;
        END $$;
    """)


def downgrade() -> None:
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute("DROP FUNCTION IF EXISTS ma_fts(text)")
