"""Address book: a contact's birthday can be left out of the birthday calendar

contact.birthday_in_calendar (on by default): whether the birthday is in the list, the hint,
the notification and the calendar other programs subscribe to.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-26 16:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('contact', sa.Column('birthday_in_calendar', sa.Boolean(), nullable=False,
                                       server_default=sa.true()))


def downgrade() -> None:
    op.drop_column('contact', 'birthday_in_calendar')
