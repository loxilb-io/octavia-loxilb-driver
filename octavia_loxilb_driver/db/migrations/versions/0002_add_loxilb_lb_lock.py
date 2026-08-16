"""add loxilb_lb_lock table

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-25 00:00:00.000000

Plan 02-09 (CR-NEW-02) gap-closure: dedicated lock table keyed on
``service_name`` so ``ResourceMappingStore.with_lb_locked`` can SELECT ...
FOR UPDATE exactly one row regardless of mapping-row state (fixes
MultipleResultsFound on multi-row LBs AND the no-lock window for new
resources).

This DDL was originally added by editing the body of the already-published
``0001_initial_loxilb_resource_mapping_schema.py`` revision in Plan 02-06,
which broke the Alembic append-only revision contract: operators sitting at
revision 0001 would silently skip the new table (the revision id was
unchanged, so ``assert_schema_at_head`` passed) and crash on the first
``with_lb_locked`` call with ``OperationalError: no such table 'loxilb_lb_lock'``.

This revision restores the contract by extracting the lock-table DDL into
its own append-only revision; the body of 0001 has been reverted to its
pre-wave-4 byte-equivalent shape for the lock-table chunk.

See 02-VERIFICATION.md gaps[1] and 02-REVIEW.md CR-NEW-02 for the full
failing-condition narrative.
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "loxilb_lb_lock",
        sa.Column(
            "service_name", sa.String(255), primary_key=True, nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("loxilb_lb_lock")
