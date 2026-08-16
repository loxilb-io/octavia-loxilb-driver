# octavia_loxilb_driver/db/models.py
"""SQLAlchemy declarative ORM models for the loxilb_* tables."""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import declarative_base

# declarative_base() returns a dynamically-built class; mypy cannot treat the
# resulting variable as a valid base type, so annotate as Any (SQLAlchemy 1.4
# compatible — no DeclarativeBase requirement).
Base: Any = declarative_base()
metadata = Base.metadata


class LoxiLBResourceMapping(Base):
    """ORM model for the loxilb_resource_mapping table.

    Stores the mapping between Octavia resource UUIDs and LoxiLB composite
    service keys. Replaces the legacy /var/lib/octavia/loxilb_id_mappings.json
    file-based cache (MAP-01).
    """

    __tablename__ = "loxilb_resource_mapping"

    octavia_id = sa.Column(sa.String(36), primary_key=True)
    project_id = sa.Column(sa.String(36), nullable=False)
    octavia_resource_type = sa.Column(sa.String(32), nullable=False)
    service_name = sa.Column(sa.String(255), nullable=False)
    vip = sa.Column(sa.String(45), nullable=True)
    port = sa.Column(sa.Integer, nullable=True)
    # MAP-03: original Octavia protocol (e.g. HTTPS) before LoxiLB collapses it.
    original_protocol = sa.Column(sa.String(32), nullable=True)
    loxilb_collapsed_protocol = sa.Column(sa.String(32), nullable=True)
    created_at = sa.Column(
        sa.DateTime, nullable=False, server_default=sa.func.now()
    )
    updated_at = sa.Column(
        sa.DateTime, nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint(
            "service_name", "octavia_resource_type", name="uq_service_resource"
        ),
    )


class LoxiLBMemberMapping(Base):
    """ORM model for the loxilb_member_mapping table.

    Tracks per-member (backend) identity using a composite key so that LoxiLB
    endpoint tuples (service_name, endpoint_ip, target_port) map back to Octavia
    member UUIDs. FK + CASCADE to loxilb_resource_mapping ensures member rows are
    cleaned up when the parent pool row is deleted (MAP-04).
    """

    __tablename__ = "loxilb_member_mapping"

    member_id = sa.Column(sa.String(36), primary_key=True)
    octavia_pool_id = sa.Column(
        sa.String(36),
        sa.ForeignKey(
            "loxilb_resource_mapping.octavia_id",
            ondelete="CASCADE",
            name="fk_member_to_resource",
        ),
        nullable=False,
    )
    service_name = sa.Column(sa.String(255), nullable=False)
    endpoint_ip = sa.Column(sa.String(45), nullable=False)
    target_port = sa.Column(sa.Integer, nullable=False)
    # #51: whether the member's pool had a health monitor at program time.
    # Gates per-member operating_status feedback in HeartbeatService: a member
    # in a no-HM pool must stay NO_MONITOR (set by the create-flow) and must NOT
    # be overwritten with ONLINE/ERROR derived from the loxilb endpoint state.
    # Nullable so rows written before this column existed read as NULL/None;
    # the heartbeat treats missing/None as True (monitored) to avoid silently
    # suppressing an already-monitored member. server_default sa.true() means
    # backends that materialise the default give pre-existing rows the
    # monitored (back-compat) value.
    has_health_monitor = sa.Column(
        sa.Boolean, nullable=True, server_default=sa.true()
    )
    created_at = sa.Column(
        sa.DateTime, nullable=False, server_default=sa.func.now()
    )

    __table_args__ = (
        sa.UniqueConstraint(
            "service_name",
            "endpoint_ip",
            "target_port",
            name="uq_member_endpoint",
        ),
        sa.Index("ix_member_pool_id", "octavia_pool_id"),
    )


class LoxiLBLbLock(Base):
    """ORM model for the loxilb_lb_lock table — dedicated cross-process lock rows.

    Plan 02-06 (CR-03) gap-closure: introduce a separate single-column lock
    table keyed on ``service_name`` so that ``ResourceMappingStore.with_lb_locked``
    can ``SELECT ... FOR UPDATE`` exactly one row regardless of how many
    ``loxilb_resource_mapping`` rows exist for the same LB. The previous design
    selected on the non-unique ``service_name`` column of
    ``loxilb_resource_mapping`` and (a) raised ``MultipleResultsFound`` for
    multi-row LBs, and (b) acquired no lock at all when zero rows matched the
    new-resource case. This table guarantees the lock target always exists
    (upserted via ``session.merge``) before the FOR UPDATE is issued.

    WR-NEW-03 (Plan 02-10) — cleanup mechanism: lock rows are deleted by
    ``ResourceMappingStore.delete_resource_mapping`` when the LAST mapping
    row for a given ``service_name`` is removed. The previous ORM docstring
    claimed the table would never grow without bound because rows were
    capped by the live-LB count and never deleted — operationally fragile
    because each unique service_name created a permanent row in CI /
    tempest workflows that create-and-delete many unique LBs.

    Why application-level cleanup instead of an ON DELETE CASCADE FK from
    ``loxilb_lb_lock.service_name`` to ``loxilb_resource_mapping.service_name``:
    the loxilb_resource_mapping table holds MULTIPLE rows per ``service_name``
    (loadbalancer + listener + pool + healthmonitor of the same LB share
    service_name; only the composite ``(service_name, octavia_resource_type)``
    is unique — see ``uq_service_resource``). A FK target must reference a
    UNIQUE column; service_name alone is NOT unique by design. The Plan
    02-10 originally proposed adding a single-column UNIQUE constraint on
    service_name and a CASCADE FK on top, but that would break the
    existing multi-row tests in ``test_with_lb_locked_multi_resource``
    (CR-03 gap-closure regression guard) and the multi-resource data
    model documented in 02-RESEARCH.md. The application-level cleanup in
    ``delete_resource_mapping`` provides the same operational guarantee
    (no orphan lock rows) without violating the data model — see the
    test_lock_row_cascades_on_resource_delete regression test for proof.
    """

    __tablename__ = "loxilb_lb_lock"

    service_name = sa.Column(sa.String(255), primary_key=True, nullable=False)
