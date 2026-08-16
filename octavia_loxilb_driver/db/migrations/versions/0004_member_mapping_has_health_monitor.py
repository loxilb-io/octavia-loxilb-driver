"""add has_health_monitor to loxilb_member_mapping

Revision ID: 0004
Revises: 0003
Create Date: 2026-06-03 00:00:00.000000

Bug #51: the HeartbeatService overwrote the create-flow NO_MONITOR
operating_status of a member whose pool has NO health monitor, because the
member-mapping row carried no signal about whether the member is monitored.
The heartbeat mapped the loxilb endpoint ``currState='ok'`` to ONLINE for
EVERY member, racing the create-flow NO_MONITOR push (4/5 GREEN, 1/5 RED in
the octavia-tempest MemberAPITest member-create assertion).

This revision adds a nullable ``has_health_monitor`` boolean (server_default
TRUE) so the heartbeat can skip endpoint-state feedback for unmonitored
members. NULLABLE + server_default TRUE is deliberate: rows written before
this column existed read as NULL/None and the heartbeat treats missing/None
as monitored (True), so an already-monitored member is never silently
suppressed; backends that materialise the column default give pre-existing
rows the same monitored (back-compat) value.

Append-only revision (Alembic contract — see 0002's docstring for the
cautionary tale of editing a published revision body).
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "loxilb_member_mapping",
        sa.Column(
            "has_health_monitor",
            sa.Boolean(),
            nullable=True,
            server_default=sa.true(),
        ),
    )


def downgrade() -> None:
    op.drop_column("loxilb_member_mapping", "has_health_monitor")
