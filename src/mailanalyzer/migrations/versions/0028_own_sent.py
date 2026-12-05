"""Own sent mail

* message.own_sent: a copy of a mail the user sent – stored by the app when
  sending, or found in the Sent folder of a mailbox with one of its own sender
  addresses. It was never delivered to the user, so the delivery checks
  (DKIM, SPF, DMARC) do not apply: no red light in "Sent" (Review 7, C8).

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-05 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.add_column(sa.Column('own_sent', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE message SET own_sent = true WHERE source = 'sent'")


def downgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.drop_column('own_sent')
