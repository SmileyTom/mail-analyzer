"""Address book: deleted contacts wait in a trash before they are gone

* contact_trash: a deleted contact with everything it had, for 30 days.

Deleted contacts leave the tables of the address book at once – nothing that
reads contacts has to know about the trash.

Row-level security (Postgres): the table belongs to its owner.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-25 19:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"


def upgrade() -> None:
    op.create_table(
        'contact_trash',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('uid', sa.String(64), nullable=False),
        sa.Column('name', sa.String(256), nullable=False, server_default=''),
        sa.Column('summary', sa.String(512), nullable=True),
        sa.Column('source', sa.String(16), nullable=False, server_default='app'),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('data', sa.JSON(), nullable=False),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    op.execute("ALTER TABLE contact_trash ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY ma_contact_trash_own ON contact_trash FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    op.drop_table('contact_trash')
