"""WR-NEW-03 application-level cleanup placeholder (no DDL change)

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-25 00:00:00.000000

Plan 02-10 (WR-NEW-03) gap-closure: the loxilb_lb_lock table introduced by
revision 0002 had no cleanup mechanism — rows accumulated one per unique
``service_name`` and were never deleted, so CI/tempest workflows that
create-and-delete many unique LBs would grow the table without bound.

Plan 02-10 originally proposed adding a single-column UNIQUE constraint on
``loxilb_resource_mapping.service_name`` and an ON DELETE CASCADE FK from
``loxilb_lb_lock.service_name`` to that target. That proposal was rejected
during execution (deviation Rule 4) because it conflicts with the existing
data model: ``loxilb_resource_mapping`` holds MULTIPLE rows per
``service_name`` (loadbalancer + listener + pool + healthmonitor of the
same LB share ``service_name``; only the composite
``(service_name, octavia_resource_type)`` is unique — see
``uq_service_resource``). Adding a single-column UNIQUE on ``service_name``
breaks the regression test ``test_with_lb_locked_multi_resource``
(02-06 CR-03 gap-closure guard for multi-row LBs).

The cleanup mechanism is therefore application-level rather than DDL-level:
``ResourceMappingStore.delete_resource_mapping`` deletes the matching
``loxilb_lb_lock`` row when the LAST mapping row with that
``service_name`` is removed. The functional acceptance ("delete LB row
→ no orphan lock row") is met by
``test_lock_row_cascades_on_resource_delete``.

This revision is intentionally a NO-OP so the alembic chain
(0001 → 0002 → 0003) advances and downstream revisions can build on it.
The down_revision="0002" linkage is the load-bearing artifact for the
verification chain; the upgrade()/downgrade() bodies are empty by design.

See 02-VERIFICATION.md Anti-Patterns table (WR-NEW-03) and 02-10-SUMMARY.md
"Deviations from Plan" for the architectural rationale.
"""

# revision identifiers, used by Alembic.
revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # WR-NEW-03 cleanup is application-level (see module docstring).
    # No DDL change in this revision.
    pass


def downgrade() -> None:
    # WR-NEW-03 cleanup is application-level (see module docstring).
    # No DDL change in this revision.
    pass
