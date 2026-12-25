"""Address book: users share contacts with each other

* share_link: two users agreed (or not) to share contacts; each has a row about the other.
* contact_share: a contact, or a whole address book, shared for reading or writing.
* share_skip: a shared contact its receiver does not want.
* contact.shared_from / shared_owner / shared_level: the receiver's copy of a shared contact.

Every row belongs to one user; what concerns two users is written by the app for both.

Row-level security (Postgres): the tables belong to their owner.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-26 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('share_link', 'contact_share', 'share_skip')


def upgrade() -> None:
    op.add_column('contact', sa.Column('shared_from', sa.Integer(), nullable=True))
    op.add_column('contact', sa.Column('shared_owner', sa.Integer(), nullable=True))
    op.add_column('contact', sa.Column('shared_level', sa.String(8), nullable=True))
    op.add_column('contact', sa.Column('shared_rev', sa.Integer(), nullable=True))
    op.create_index('ix_contact_shared_from', 'contact', ['shared_from'])
    # one copy of a shared contact per address book
    op.create_index('uq_contact_shared_copy', 'contact', ['owner_id', 'shared_from'], unique=True)
    op.create_table(
        'share_link',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('peer_id', sa.Integer(), nullable=False, index=True),
        sa.Column('state', sa.String(12), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'peer_id', name='uq_share_link_owner_peer'),
    )
    op.create_table(
        'contact_share',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('grantee_id', sa.Integer(), nullable=False, index=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('level', sa.String(8), nullable=False, server_default='read'),
        sa.Column('with_tags', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('with_expectation', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'grantee_id', 'contact_id', name='uq_contact_share'),
    )
    # NULLs are distinct in a unique constraint: the whole address book once per pair of users
    op.create_index('uq_contact_share_book', 'contact_share', ['owner_id', 'grantee_id'], unique=True,
                    sqlite_where=sa.text('contact_id IS NULL'), postgresql_where=sa.text('contact_id IS NULL'))
    op.create_table(
        'share_skip',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('source_id', sa.Integer(), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'source_id', name='uq_share_skip'),
    )
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
    op.drop_index('uq_contact_shared_copy', table_name='contact')
    op.drop_index('ix_contact_shared_from', table_name='contact')
    with op.batch_alter_table('contact') as t:
        for name in ('shared_from', 'shared_owner', 'shared_level', 'shared_rev'):
            t.drop_column(name)
