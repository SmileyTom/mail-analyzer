"""Full-text search function only returns the calling user's mail

ma_fts (0016) runs with the owner's rights and returned the ids of every
matching mail; the app limited them to the user afterwards. Anyone running
SQL as ma_rls could still learn which ids match a word. The function now
applies the user's access itself for requests that run as ma_rls; system
context (the owner) is unchanged.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-03 18:25:00
"""
from alembic import op


revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None

# must match the expression of ix_message_fts (and search.FTS_DOCUMENT)
DOCUMENT = ("coalesce(message.subject, '') || ' ' || coalesce(message.from_name, '') || ' ' || "
            "coalesce(message.from_addr, '') || ' ' || coalesce(message.to_addrs, '') || ' ' || "
            "coalesce(message.body_text, '')")


def _create(limit_to_user: bool) -> None:
    # current_setting('role') still names the caller's SET ROLE inside SECURITY DEFINER
    user = ("AND (current_setting('role') <> 'ma_rls' OR message.id IN "
            "(SELECT message_id FROM message_access WHERE owner_id = ma_uid()))") if limit_to_user else ""
    op.execute(f"""
        DO $$
        BEGIN
          EXECUTE format($f$
            CREATE OR REPLACE FUNCTION ma_fts(q text) RETURNS SETOF integer
            LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, %I AS
            $body$ SELECT message.id FROM message
                   WHERE to_tsvector('simple', {DOCUMENT}) @@ websearch_to_tsquery('simple', q) {user} $body$
          $f$, current_schema());
        END $$;
    """)


def upgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        _create(True)


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        _create(False)
