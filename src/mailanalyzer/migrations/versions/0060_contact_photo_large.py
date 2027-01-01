"""Contact photos: a larger picture for the card of a contact

contact_photo.large: a JPEG of at most 1024 x 1024, kept next to the one of 512 where what came
in was larger. The card of a contact shows its photo over the whole width; devices go on getting
the picture of 512. Photos stored before keep what they have.

Revision ID: 0060
Revises: 0059
Create Date: 2027-01-01 14:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0060'
down_revision = '0059'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('contact_photo', sa.Column('large', sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column('contact_photo', 'large')
