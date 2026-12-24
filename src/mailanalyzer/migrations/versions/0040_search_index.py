"""New search index: umlauts, parts of words, addresses, names of attachments

ma_words(...) turns a mail into the words of the index ix_message_words:

* the words of subject, sender, recipients, names of attachments and text, with
  umlauts and accents written out (ma_fold: "Müller" and "Mueller" are one word);
  addresses and file names also in their pieces
* ~rechnung      an ending of a longer word in subject or sender ("Jahresabrechnung")
* @firma.de      the domain of a sender or recipient
* .firma.de      a domain above it
* <a@firma.de    the whole address

ma_find(query, patterns) searches it like ma_search (0039) did with the old index:
with the owner's rights, limited to the user's own mail. Its words must be written
by search.fold, which does the same as ma_fold.

On an archive with mail the index is built in the background (searchindex.py), the
old one (ix_message_fts) is used until then.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-24 18:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None

SMALL = 2000      # up to this many mails the index is built right here

ACCENTS = ("éèêëáàâãåíìîïóòôõúùûçñÉÈÊËÁÀÂÃÅÍÌÎÏÓÒÔÕÚÙÛÇÑ", "eeeeaaaaaiiiioooouuucneeeeaaaaaiiiioooouuucn")
MARKS = "\u0300\u0301\u0302\u0303\u0308\u0327"      # combining; dropped after the umlauts are written out

OLD_INDEX = ("CREATE INDEX IF NOT EXISTS ix_message_fts ON message USING gin (to_tsvector('simple', "
             "coalesce(subject, '') || ' ' || coalesce(from_name, '') || ' ' || "
             "coalesce(from_addr, '') || ' ' || coalesce(to_addrs, '') || ' ' || "
             "coalesce(body_text, '')))")
WORDS = "ma_words(subject, from_name::text, from_addr::text, to_addrs, attachment_names, body_text)"
NEW_INDEX = f"CREATE INDEX ix_message_words ON message USING gin ({WORDS})"


def _fold(x: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ẞ", "ss"),
                 ("a\u0308", "ae"), ("o\u0308", "oe"), ("u\u0308", "ue"),
                 ("A\u0308", "Ae"), ("O\u0308", "Oe"), ("U\u0308", "Ue")):
        x = f"replace({x}, '{a}', '{b}')"
    return f"translate({x}, '{ACCENTS[0]}{MARKS}', '{ACCENTS[1]}')"


# names with their schema: the index is also built where the search path is empty (pg_restore)
FUNCTIONS = f"""
    CREATE OR REPLACE FUNCTION {{schema}}.ma_fold(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS
    $f$ SELECT {_fold("$1")} $f$;

    CREATE OR REPLACE FUNCTION {{schema}}.ma_words(subject text, from_name text, from_addr text, to_addrs text,
                                                   files text, body text)
    RETURNS tsvector LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $f$
      SELECT to_tsvector('simple'::regconfig, {{schema}}.ma_fold(concat_ws(' ', subject, from_name, from_addr, to_addrs,
                 translate(concat_ws(' ', from_addr, to_addrs), '@._+-', '     '),
                 files, translate(files, '._-', '   '), body)))
          || array_to_tsvector(ARRAY(
             SELECT '~' || substr(w, i)
               FROM regexp_split_to_table(lower({{schema}}.ma_fold(concat_ws(' ', subject, from_name, from_addr))),
                                          '[^a-zß-ɏ]+') w, generate_series(2, length(w) - 3) i
              WHERE length(w) <= 60
             UNION SELECT '<' || left(a, 300) FROM {{schema}}.ma_addresses(from_addr, to_addrs) a
             UNION SELECT '@' || left(split_part(a, '@', -1), 300) FROM {{schema}}.ma_addresses(from_addr, to_addrs) a
              WHERE a LIKE '%@_%'
             UNION SELECT substr(d, i, 300)
               FROM (SELECT left(split_part(a, '@', -1), 300) d FROM {{schema}}.ma_addresses(from_addr, to_addrs) a) x,
                    generate_series(1, length(d)) i
              WHERE substr(d, i, 1) = '.' AND substr(d, i + 1) LIKE '_%._%'))
    $f$;
"""
ADDRESSES = """
    CREATE OR REPLACE FUNCTION {schema}.ma_addresses(from_addr text, to_addrs text) RETURNS SETOF text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $f$
      SELECT a FROM regexp_split_to_table(lower({schema}.ma_fold(concat_ws(',', from_addr, to_addrs))), '[,[:space:]]+') a
       WHERE a <> ''
    $f$;
"""
FIND = f"""
    CREATE OR REPLACE FUNCTION {{schema}}.ma_find(q tsquery, patterns text[] DEFAULT NULL) RETURNS SETOF integer
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, {{schema}} AS $f$
      SELECT message.id FROM message
       WHERE {WORDS} @@ replace(q::text, ' <-> ', ' & ')::tsquery
         AND (patterns IS NULL OR concat_ws(' ', subject, from_name, from_addr, to_addrs,
                  translate(concat_ws(' ', from_addr, to_addrs), '@._+-', '     '),
                  attachment_names, translate(attachment_names, '._-', '   '), body_text) ~ ALL (patterns))
         AND (current_setting('role') <> 'ma_rls' OR message.id IN
              (SELECT message_id FROM message_access WHERE owner_id = ma_uid()))
    $f$;
    REVOKE ALL ON FUNCTION {{schema}}.ma_find(tsquery, text[]) FROM PUBLIC;
    DO $$ BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ma_rls') THEN
        GRANT EXECUTE ON FUNCTION {{schema}}.ma_find(tsquery, text[]) TO ma_rls;
      END IF;
    END $$;
"""


def upgrade() -> None:
    op.add_column('message', sa.Column('attachment_names', sa.Text(), nullable=True))
    conn = op.get_bind()
    if conn.dialect.name != 'postgresql':
        return
    schema = conn.exec_driver_sql("SELECT quote_ident(current_schema())").scalar()
    fold, words = FUNCTIONS.split("CREATE OR REPLACE FUNCTION {schema}.ma_words", 1)
    for sql in (fold, ADDRESSES, "CREATE OR REPLACE FUNCTION {schema}.ma_words" + words, FIND):
        conn.exec_driver_sql(sql.replace("{schema}", schema).replace("%", "%%"))      # the driver reads %
    if conn.exec_driver_sql(f"SELECT count(*) FROM (SELECT 1 FROM message LIMIT {SMALL + 1}) x").scalar() <= SMALL:
        conn.exec_driver_sql(NEW_INDEX)
        conn.exec_driver_sql("DROP INDEX IF EXISTS ix_message_fts")


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == 'postgresql':
        conn.exec_driver_sql("DROP INDEX IF EXISTS ix_message_words")
        for f in ("ma_find(tsquery, text[])", "ma_words(text, text, text, text, text, text)", "ma_addresses(text, text)",
                  "ma_fold(text)"):
            conn.exec_driver_sql(f"DROP FUNCTION IF EXISTS {f}")
        conn.exec_driver_sql(OLD_INDEX)
    # not in batch mode: SQLite would copy the table and lose the index on lower(from_addr) (0036)
    op.drop_column('message', 'attachment_names')
