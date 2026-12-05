"""Check signed and encrypted mail again

* Review 7 fixed the reading of S/MIME signatures from Thunderbird and Outlook
  (indefinite lengths, Microsoft attributes – shown as "unreadable" or wrongly as
  "signature invalid") and uses public keys attached to OpenPGP mail. Only mail
  whose stored result names S/MIME or OpenPGP is checked again: end-to-end,
  indicators (they take over its warnings) and transport – as an upgrade from
  pipeline version 7. DKIM, SPF and DMARC stay as they are.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-05 17:30:00
"""
from alembic import op


revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE message SET analysis_version = 7 WHERE analysis_version > 7 AND id IN "
               "(SELECT message_id FROM analysis_result WHERE module = 'e2e' "
               "AND (summary LIKE 'S/MIME%' OR summary LIKE 'OpenPGP%'))")


def downgrade() -> None:
    pass        # checking again changes nothing that needs undoing
