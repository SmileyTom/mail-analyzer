"""Protected subjects in the outbox history

* outgoing.subject: an encrypted mail with a protected subject kept the real
  subject in the outbox until version 1.6 (Review 7, C3). Where the stored sent
  copy shows only the placeholder ("..." or "[...]"), the outbox row now shows
  the same. The real subject stays readable in the decrypted mail.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-05 17:00:00
"""
from alembic import op


revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE outgoing SET subject = (SELECT m.subject FROM message m WHERE m.id = outgoing.message_id) "
               "WHERE message_id IN (SELECT id FROM message WHERE subject IN ('...', '[...]'))")


def downgrade() -> None:
    pass        # the real subjects are not kept anywhere in plain text
