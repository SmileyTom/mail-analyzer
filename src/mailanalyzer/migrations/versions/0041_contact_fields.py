"""Address book: telephone numbers, postal addresses, web pages and more of a contact

* contact: parts of the name, organisation, job title, birthday, a UID that stays
  (vCard, devices) and the vCard lines the app does not know.
* contact_phone, contact_postal, contact_url: any number of each per contact.

A contact no longer needs an e-mail address.

Row-level security (Postgres): the new tables belong to their owner.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-25 12:00:00
"""
import uuid

from alembic import op
import sqlalchemy as sa


revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('contact_phone', 'contact_postal', 'contact_url')
COLUMNS = (('given_name', 128), ('family_name', 128), ('prefix', 64), ('suffix', 64), ('nickname', 128),
           ('organization', 256), ('job_title', 128), ('birthday', 10))


def _child(name: str, *columns) -> None:
    op.create_table(
        name,
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('contact_id', sa.Integer(), sa.ForeignKey('contact.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        *columns,
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )


def upgrade() -> None:
    for name, size in COLUMNS:
        op.add_column('contact', sa.Column(name, sa.String(size), nullable=True))
    op.add_column('contact', sa.Column('uid', sa.String(64), nullable=True))
    op.add_column('contact', sa.Column('extra', sa.JSON(), nullable=True))
    bind = op.get_bind()
    contact = sa.table('contact', sa.column('id', sa.Integer), sa.column('uid', sa.String))
    # all users' rows: the migration runs as the owner of the tables, outside row-level security
    for (cid,) in bind.execute(sa.select(contact.c.id)).all():
        bind.execute(contact.update().where(contact.c.id == cid).values(uid=str(uuid.uuid4())))
    with op.batch_alter_table('contact') as t:
        t.alter_column('uid', existing_type=sa.String(64), nullable=False)
        t.create_unique_constraint('uq_contact_owner_uid', ['owner_id', 'uid'])
    _child('contact_phone',
           sa.Column('number', sa.String(64), nullable=False),
           sa.Column('number_norm', sa.String(32), nullable=False, index=True),
           sa.Column('label', sa.String(64), nullable=True),
           sa.Column('position', sa.Integer(), nullable=False, server_default='0'))
    _child('contact_postal',
           sa.Column('label', sa.String(64), nullable=True),
           sa.Column('street', sa.String(256), nullable=True),
           sa.Column('extended', sa.String(256), nullable=True),
           sa.Column('postal_code', sa.String(32), nullable=True),
           sa.Column('city', sa.String(128), nullable=True),
           sa.Column('region', sa.String(128), nullable=True),
           sa.Column('country', sa.String(128), nullable=True),
           sa.Column('position', sa.Integer(), nullable=False, server_default='0'))
    _child('contact_url',
           sa.Column('url', sa.String(1024), nullable=False),
           sa.Column('label', sa.String(64), nullable=True))
    if bind.dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY ma_{table}_own ON {table} FOR ALL USING ({OWN}) WITH CHECK ({OWN})")


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
    with op.batch_alter_table('contact') as t:
        t.drop_constraint('uq_contact_owner_uid', type_='unique')
        for name in ('uid', 'extra', *(c for c, _ in COLUMNS)):
            t.drop_column(name)
