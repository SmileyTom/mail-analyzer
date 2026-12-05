"""Further own keys of an address

* key_directory.extra: a public key the owner of an address uses in another
  mail program (Thunderbird, Proton …) and marked as "also mine". Mail to the
  address is then encrypted to the app key and to this key, so both programs
  can read it (Review 7, B1). Public data only, no private part in the app.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-05 16:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('key_directory') as batch_op:
        batch_op.add_column(sa.Column('extra', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('key_directory') as batch_op:
        batch_op.drop_column('extra')
