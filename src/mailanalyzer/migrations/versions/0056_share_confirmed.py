"""Shared contacts: the receiver says once that they know the contact

contact.share_confirmed_at: until it is set, the addresses of a contact that another user
shares take no warning of the traffic light away (look-alike of a known domain, the name of
an own contact with a foreign address) – review 8b, H8-02. Contacts shared before this start
without it.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-28 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0056'
down_revision = '0055'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('contact', sa.Column('share_confirmed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('contact', 'share_confirmed_at')
