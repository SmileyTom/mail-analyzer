"""Mails with a Date header far in the past or future lose that date

A date like the year 9999 was stored as the sender wrote it. Such a row could not be shown
in local time and, on Postgres, not be read back at all: the mail list answered with an
error and the analysis stopped (SR8 B8-11). New mails are checked when they are read in;
this clears what is already stored. The date of delivery is kept.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-28 10:00:00
"""
from alembic import op


revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE message SET date = NULL WHERE date < '1970-01-01' OR date >= '2101-01-01'")


def downgrade() -> None:
    pass
