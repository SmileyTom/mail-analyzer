"""Authentication result at delivery and the delivery time

The traffic light no longer relies on the Date header, which the sender
writes. message.auth_dmarc_delivery keeps the DMARC result of the user's own
provider (Authentication-Results of a trusted authserv-id), message.delivered_at
the time the provider stored the mail (IMAP INTERNALDATE).

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-03 22:10:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.add_column(sa.Column('auth_dmarc_delivery', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE message SET delivered_at = (SELECT min(location.internaldate) FROM location "
               "WHERE location.message_id = message.id)")


def downgrade() -> None:
    with op.batch_alter_table('message') as batch_op:
        batch_op.drop_column('delivered_at')
        batch_op.drop_column('auth_dmarc_delivery')
