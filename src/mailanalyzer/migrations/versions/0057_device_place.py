"""Device passwords: where one was last used from

api_token.last_country / last_net / last_org: kept with the time of the last use and shown on
the page of the devices, so that a user can see when a password is used from somewhere they
are not (review 8b, H8-06).

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-28 15:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0057'
down_revision = '0056'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('api_token', sa.Column('last_country', sa.String(length=2), nullable=True))
    op.add_column('api_token', sa.Column('last_net', sa.String(length=16), nullable=True))
    op.add_column('api_token', sa.Column('last_org', sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column('api_token', 'last_org')
    op.drop_column('api_token', 'last_net')
    op.drop_column('api_token', 'last_country')
