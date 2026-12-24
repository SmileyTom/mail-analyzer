"""Address book: tags for contacts, domains and addresses

* contact_domain: domains of a contact, with the switch "new addresses join by themselves".
* contact_tag: a tag of a contact, a domain or an address that confirmed mail gets.
* contact_address: when it was added, whether it joined by itself and was looked at,
  whether its mail also gets the tags of contact and domain.
* message_user_state.tags_done: the tags of a mail are decided once.

Row-level security (Postgres): both tables belong to their owner.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-24 12:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0037'
down_revision = '0036'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('contact_domain', 'contact_tag')


def upgrade() -> None:
    op.create_table(
        'contact_domain',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('domain', sa.String(255), nullable=False),
        sa.Column('include_sub', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('auto_add', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('skipped', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'domain', name='uq_contact_domain_owner_domain'),
    )
    op.create_table(
        'contact_tag',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('tag_id', sa.Integer(), sa.ForeignKey('tag.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('domain_id', sa.Integer(), sa.ForeignKey('contact_domain.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('address_id', sa.Integer(), sa.ForeignKey('contact_address.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('tag_id', 'contact_id'),
        sa.UniqueConstraint('tag_id', 'domain_id'),
        sa.UniqueConstraint('tag_id', 'address_id'),
    )
    op.add_column('contact_address', sa.Column('created_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('contact_address', sa.Column('auto_added', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('contact_address', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('contact_address', sa.Column('inherit_tags', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('message_user_state', sa.Column('tags_done', sa.Boolean(), nullable=True))
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    op.drop_table('contact_tag')
    op.drop_table('contact_domain')
    with op.batch_alter_table('contact_address') as t:
        for col in ('created_at', 'auto_added', 'reviewed_at', 'inherit_tags'):
            t.drop_column(col)
    with op.batch_alter_table('message_user_state') as t:
        t.drop_column('tags_done')
