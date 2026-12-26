"""Profile pictures of the users

app_user.avatar: "b:<key>" a picture that comes with the app, "u:<sha256>" an own one, NULL the initials.
user_avatar: the own picture as the app drew it (WebP: the picture, a still one, a small one).
Every user reads it, only its owner writes it.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-27 10:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0053'
down_revision = '0052'
branch_labels = None
depends_on = None

OWN = "user_id = ma_uid()"


def upgrade() -> None:
    op.add_column('app_user', sa.Column('avatar', sa.String(length=80), nullable=True))
    op.create_table(
        'user_avatar',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('app_user.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('still', sa.LargeBinary(), nullable=False),
        sa.Column('thumb', sa.LargeBinary(), nullable=False),
        sa.Column('animated', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_user_avatar_sha256', 'user_avatar', ['sha256'])
    if op.get_bind().dialect.name != 'postgresql':
        return
    # grants on new tables come from the default privileges of 0015
    op.execute("ALTER TABLE user_avatar ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY ma_user_avatar_read ON user_avatar FOR SELECT USING (true)")
    op.execute(f"CREATE POLICY ma_user_avatar_insert ON user_avatar FOR INSERT WITH CHECK ({OWN})")
    op.execute(f"CREATE POLICY ma_user_avatar_update ON user_avatar FOR UPDATE USING ({OWN}) WITH CHECK ({OWN})")
    op.execute(f"CREATE POLICY ma_user_avatar_delete ON user_avatar FOR DELETE USING ({OWN})")


def downgrade() -> None:
    op.drop_table('user_avatar')
    op.drop_column('app_user', 'avatar')
