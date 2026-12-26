"""Address book: which contacts phones and tablets are given

contact.on_devices: whether the address book for devices holds the contact. The contacts
that are there stay on the devices; new ones follow what each user chose.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-26 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('contact', sa.Column('on_devices', sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column('contact', 'on_devices')
