"""Address book for devices: every card gets a name that stays, and changes are written down

* contact.dav_name: the name of the card for devices (CardDAV), contact.rev: counts its changes,
  contact.dropped: addresses a device took away, with what the app knew about them.
* contact_change: what changed in an address book, in order ("what is new since …?").
* dav_resource: cards a device keeps there that are not contacts (groups), stored as they came.

Row-level security (Postgres): both tables belong to their owner.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-25 21:00:00
"""
import re
import uuid

from alembic import op
import sqlalchemy as sa


revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None

OWN = "owner_id = ma_uid()"
TABLES = ('contact_change', 'dav_resource')


def upgrade() -> None:
    op.add_column('contact', sa.Column('dav_name', sa.String(255), nullable=True))
    op.add_column('contact', sa.Column('rev', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('contact', sa.Column('dropped', sa.JSON(), nullable=True))
    bind = op.get_bind()
    contact = sa.table('contact', sa.column('id', sa.Integer), sa.column('uid', sa.String),
                       sa.column('owner_id', sa.Integer), sa.column('dav_name', sa.String))
    taken: set[tuple[int, str]] = set()
    # all users' rows: the migration runs as the owner of the tables, outside row-level security
    for cid, uid, owner in bind.execute(sa.select(contact.c.id, contact.c.uid, contact.c.owner_id).order_by(contact.c.id)).all():
        name = (uid if re.fullmatch(r"[A-Za-z0-9._-]{1,200}", uid or "") else str(uuid.uuid4())) + ".vcf"
        if (owner, name.lower()) in taken:
            name = str(uuid.uuid4()) + ".vcf"
        taken.add((owner, name.lower()))
        bind.execute(contact.update().where(contact.c.id == cid).values(dav_name=name))
    with op.batch_alter_table('contact') as t:
        t.alter_column('dav_name', existing_type=sa.String(255), nullable=False)
        t.create_unique_constraint('uq_contact_owner_dav_name', ['owner_id', 'dav_name'])
    op.create_table(
        'contact_change',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('dav_name', sa.String(255), nullable=False),
        sa.Column('deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'dav_resource',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('owner_id', sa.Integer(), nullable=False, index=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('etag', sa.String(64), nullable=False),
        sa.Column('data', sa.Text(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('owner_id', 'name', name='uq_dav_resource_owner_name'),
    )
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
        t.drop_constraint('uq_contact_owner_dav_name', type_='unique')
        t.drop_column('dav_name')
        t.drop_column('rev')
        t.drop_column('dropped')
