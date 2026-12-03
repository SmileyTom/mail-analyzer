"""Uploads and "deleted on the server" per user

The content of a mail is stored once for all users who have it. Its row also
held the upload's file name and the "deleted on the server" mark – one user
saw the file name another user had given the same mail, and one user's
mailbox decided what another user saw as deleted. These values now live in
message_user_state, per user:

* uploaded_at / upload_name – this user uploaded the mail (when, which file)
* deleted_on_server_at – the mail is gone from all of this user's mailboxes

Existing values go to every user who has access to the mail. The old columns
message.upload_name / deleted_on_server_at stay for a downgrade (unused).

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-03 18:12:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    with op.batch_alter_table('message_user_state') as batch_op:
        batch_op.add_column(sa.Column('uploaded_at', TS, nullable=True))
        batch_op.add_column(sa.Column('upload_name', sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column('deleted_on_server_at', TS, nullable=True))
        batch_op.create_index('ix_message_user_state_uploaded_at', ['uploaded_at'])
        batch_op.create_index('ix_message_user_state_deleted_on_server_at', ['deleted_on_server_at'])
    concerned = "(m.source = 'upload' OR m.deleted_on_server_at IS NOT NULL)"
    op.execute(f"""
        INSERT INTO message_user_state (owner_id, message_id)
        SELECT a.owner_id, a.message_id FROM message_access a JOIN message m ON m.id = a.message_id
        WHERE {concerned} AND NOT EXISTS (
            SELECT 1 FROM message_user_state u WHERE u.owner_id = a.owner_id AND u.message_id = a.message_id)
    """)
    op.execute("""
        UPDATE message_user_state SET
            uploaded_at = (SELECT m.first_seen_at FROM message m WHERE m.id = message_user_state.message_id),
            upload_name = (SELECT m.upload_name FROM message m WHERE m.id = message_user_state.message_id)
        WHERE message_id IN (SELECT id FROM message WHERE source = 'upload')
    """)
    op.execute("""
        UPDATE message_user_state SET deleted_on_server_at =
            (SELECT m.deleted_on_server_at FROM message m WHERE m.id = message_user_state.message_id)
        WHERE message_id IN (SELECT id FROM message WHERE deleted_on_server_at IS NOT NULL)
    """)
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("ANALYZE message_user_state")


def downgrade() -> None:
    # the first admin's view goes back into the shared row
    op.execute("""
        UPDATE message SET
            upload_name = (SELECT u.upload_name FROM message_user_state u
                           WHERE u.message_id = message.id AND u.owner_id = 1),
            deleted_on_server_at = (SELECT u.deleted_on_server_at FROM message_user_state u
                                    WHERE u.message_id = message.id AND u.owner_id = 1)
    """)
    with op.batch_alter_table('message_user_state') as batch_op:
        batch_op.drop_index('ix_message_user_state_deleted_on_server_at')
        batch_op.drop_index('ix_message_user_state_uploaded_at')
        batch_op.drop_column('deleted_on_server_at')
        batch_op.drop_column('upload_name')
        batch_op.drop_column('uploaded_at')
