# octavia_loxilb_driver/db/store.py
"""ResourceMappingStore: SQLAlchemy CRUD + cross-process row locks for
loxilb_*_mapping tables."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Optional

from oslo_log import log as logging
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from octavia_loxilb_driver.db.models import (
    LoxiLBLbLock,
    LoxiLBMemberMapping,
    LoxiLBResourceMapping,
)

LOG = logging.getLogger(__name__)

# Bug #16: duplicate-PK detection must span two exception lineages. Plain
# SQLAlchemy (unit tests, bare SQLite) raises ``sqlalchemy.exc.IntegrityError``;
# the production session is built from oslo_db's enginefacade, whose exception
# filters translate the same condition into ``oslo_db.exception.DBDuplicateEntry``
# — which is NOT a subclass of IntegrityError. Catching only IntegrityError
# (as the original WR-W5-01 guards did) silently misses the production path, so
# a retried create_* flow's duplicate insert escaped as a DBDuplicateEntry and
# flipped the resource to ERROR. The oslo_db import is guarded so unit
# environments without oslo_db still import this module.
try:
    from oslo_db import exception as oslo_db_exception

    _DUPLICATE_KEY_ERRORS: tuple = (
        IntegrityError,
        oslo_db_exception.DBDuplicateEntry,
    )
except ImportError:  # pragma: no cover - oslo_db absent in some unit envs
    _DUPLICATE_KEY_ERRORS = (IntegrityError,)


class ResourceMappingStore:
    """Read/write the loxilb_resource_mapping and loxilb_member_mapping tables.

    The session_factory callable must return a SQLAlchemy Session each time it
    is invoked. In production, pass a factory built from oslo_db enginefacade;
    in unit tests, pass ``lambda: Session(engine)``.

    Methods:
        with_lb_locked(service_name): context manager — acquires SELECT...FOR UPDATE
            on the parent row before yielding the session for member-table writes.
        fetch_mapping_context(service_names): returns the D-40 dict shape for
            Plan 02-03's reverse translator.
        insert_legacy_mapping(...): inserts a single row from the JSON migrator
            (Plan 02-05).
        insert_resource_mapping(...): full-param CRUD insert for new code paths.
        insert_member_mapping(...): insert a member row.
        delete_resource_mapping(octavia_id): delete a resource row by PK.
    """

    def __init__(self, session_factory: Any) -> None:
        # session_factory: callable → Session
        self._session_factory = session_factory

    @contextmanager
    def with_lb_locked(self, service_name: str) -> Iterator[Session]:
        """Context manager that serializes cross-process access for a given LB.

        Lock target: the dedicated ``loxilb_lb_lock`` table (PK =
        ``service_name``) — chosen by Plan 02-06 over the non-unique
        ``service_name`` column of ``loxilb_resource_mapping`` to fix both:
          1. **Multi-row failure** — a single LoxiLB composite service maps to
             multiple Octavia resource rows (loadbalancer, listener, pool, ...)
             that share ``service_name``. A single-row scalar fetch on that
             column raised ``sqlalchemy.exc.MultipleResultsFound`` for any
             non-trivial LB.
          2. **No-lock window for new resources** — when zero mapping rows
             existed, the SELECT FOR UPDATE returned zero rows and acquired no
             row lock at all.

        Flow (Plan 02-09 — CR-NEW-01 fix):

          1. Attempt to ensure the lock row exists by calling
             ``session.merge(LoxiLBLbLock(service_name=...))`` followed by
             ``session.flush()``. ``session.merge`` is SELECT-then-INSERT, NOT
             an atomic upsert — two concurrent first-time acquirers can both
             miss the SELECT and both attempt the INSERT, in which case the
             loser raises ``IntegrityError`` on the duplicate primary key.
          2. The merge/flush is wrapped in its own try/except
             ``IntegrityError``. If raised, we ``session.rollback()`` (which
             discards the failed INSERT but leaves the session usable) and
             fall through — the winning writer has already committed the row,
             so step 3 will find it.
          3. ``SELECT ... FOR UPDATE`` on the lock row provides the actual
             serialization point. If the other writer's transaction is still
             holding the row lock, this call blocks until they commit; then it
             returns the row and we hold the lock. Both concurrent first-time
             acquirers eventually complete cleanly (block-then-proceed); the
             loser does not propagate the IntegrityError to the caller.

        Yields the live session so callers can perform member-table mutations
        inside the lock window. Commits on clean exit; rolls back on any
        exception escaping the inner blocks; always closes the session.

        NOTE: SQLite silently no-ops SELECT ... FOR UPDATE (RESEARCH Pitfall
        2) and serializes the entire DB via a single writer lock, so the
        first-time concurrent race cannot be reproduced on SQLite — unit
        tests that exercise it must run against MySQL InnoDB or PostgreSQL.
        See ``test_concurrent_first_time_acquisition_serializes_on_real_db``
        (env-gated on LOXILB_REAL_DB_URL) and the compiled-SQL assertion
        ``test_for_update_in_sql`` for the SQLite-side proof.

        IN-NEW-02 (02-VERIFICATION Anti-Patterns): ``session = factory()``
        is performed INSIDE ``try`` after binding ``session = None`` so a
        factory exception surfaces the original RuntimeError instead of
        UnboundLocalError / AttributeError from the finally block.
        """
        session: Session | None = None
        try:
            session = self._session_factory()
            # Step 1: ensure the lock row exists so the FOR UPDATE in step 2
            # always finds something to lock. session.merge() is
            # SELECT-then-INSERT and is NOT an atomic upsert — two concurrent
            # first-time acquirers both miss the SELECT and both attempt
            # INSERT, so the loser raises IntegrityError on the duplicate PK.
            # The IntegrityError can surface via either of two paths: (a) the
            # winning writer has already committed the row before we try the
            # INSERT, so the duplicate-PK check fires immediately; or (b) we
            # raced the SELECT and both wrote — the loser still raises
            # IntegrityError once the conflict is detected. In either case
            # the lock row IS committed (by the winner) by the time the
            # exception fires, so step 2's SELECT FOR UPDATE will always
            # find a row to lock.
            try:
                session.merge(LoxiLBLbLock(service_name=service_name))
                session.flush()
            except _DUPLICATE_KEY_ERRORS:
                # WR-W5-01 (REVIEW.md WR-01 fix): concurrent first-time
                # acquirer beat us to a committed INSERT (or we lost the
                # duplicate-PK check after the winner committed). Roll back
                # our failed INSERT so the session is usable, then fall
                # through to SELECT FOR UPDATE — the lock row is now
                # guaranteed to exist (committed by the winner) and our
                # FOR UPDATE will block on the winner's row lock if they
                # are still inside their lock window.
                session.rollback()

            # Step 2: acquire the row lock on the dedicated lock table.
            # service_name is the PK of loxilb_lb_lock, so this returns
            # exactly one row — never MultipleResultsFound. On real RDBMS,
            # this blocks if another writer still holds the row lock from a
            # concurrent first-time acquisition (the CR-NEW-01 serialization
            # point).
            stmt = (
                select(LoxiLBLbLock)
                .where(LoxiLBLbLock.service_name == service_name)
                .with_for_update()  # SELECT ... FOR UPDATE — no-op on SQLite
            )
            session.execute(stmt).scalar_one()

            yield session
            session.commit()
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def fetch_mapping_context(
        self, service_names: list[str]
    ) -> dict[str, dict]:
        """Return D-40 dict for use by Plan 02-03's loxilb_to_octavia translator.

        Shape: {service_name: {'original_protocol', 'octavia_id', 'project_id',
                               'vip', 'port'}}

        Args:
            service_names: list of LoxiLB composite service-name strings.

        Returns:
            dict keyed by service_name; value is a sub-dict with the five fields
            that the reverse translator depends on.
        """
        # IN-NEW-02: session bound to None outside try; assignment inside
        # so a factory exception surfaces the original RuntimeError.
        session: Session | None = None
        try:
            session = self._session_factory()
            rows = (
                session.execute(
                    select(LoxiLBResourceMapping).where(
                        LoxiLBResourceMapping.service_name.in_(service_names)
                    )
                )
                .scalars()
                .all()
            )
            return {
                str(r.service_name): {
                    "original_protocol": r.original_protocol,
                    "octavia_id": r.octavia_id,
                    "project_id": r.project_id,
                    "vip": r.vip,
                    "port": r.port,
                }
                for r in rows
            }
        finally:
            if session is not None:
                session.close()

    def insert_legacy_mapping(
        self,
        octavia_id: str,
        project_id: str,
        octavia_resource_type: str,
        service_name: str,
        vip: str | None,
        port: int | None,
        original_protocol: str | None,
        loxilb_collapsed_protocol: str | None,
    ) -> None:
        """Insert a single row from the JSON→DB migrator (Plan 02-05).

        Note: For migrator use, prefer ``insert_legacy_mappings_atomic`` which
        provides all-or-nothing batch semantics (WR-HOLDOVER-01 fix). This
        per-row method is retained for any future single-row callers.

        original_protocol is NULL for legacy rows because the JSON cache did
        not record the original Octavia protocol (only the LoxiLB-collapsed one).
        """
        # IN-NEW-02: session bound to None outside try; assignment inside.
        session: Session | None = None
        try:
            session = self._session_factory()
            row = LoxiLBResourceMapping(
                octavia_id=octavia_id,
                project_id=project_id,
                octavia_resource_type=octavia_resource_type,
                service_name=service_name,
                vip=vip,
                port=port,
                original_protocol=original_protocol,
                loxilb_collapsed_protocol=loxilb_collapsed_protocol,
            )
            session.add(row)
            session.commit()
            LOG.debug(
                "loxilb:Inserted legacy mapping octavia_id=%s service_name=%s",
                octavia_id,
                service_name,
            )
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def insert_legacy_mappings_atomic(
        self, records: list[dict[str, Any]]
    ) -> int:
        """Insert all legacy mapping records in a SINGLE transaction (WR-HOLDOVER-01).

        Replaces the migrator's per-row commit loop with an all-or-nothing
        batch insert. If any record violates a constraint (or any other
        Exception is raised during ``session.add_all`` / ``session.commit``),
        the entire batch is rolled back — zero rows are committed — and the
        exception is re-raised so the migrator can quarantine the source file
        and raise ``MigrationError`` for the operator.

        This eliminates the partial-migration failure mode where a mid-loop
        failure left N committed rows and (N+1..end) un-attempted, which on
        rerun produced duplicate-PK errors and left the operator stuck.

        Args:
            records: list of dicts, each carrying the keys
                octavia_id, project_id, octavia_resource_type, service_name,
                vip, port, original_protocol, loxilb_collapsed_protocol.

        Returns:
            The inserted row count (== ``len(records)`` on success).

        Raises:
            Any sqlalchemy Exception is re-raised after rollback so the
            caller can route it through ``MigrationError`` for quarantine.
        """
        session: Session | None = None
        try:
            session = self._session_factory()
            orm_rows = [
                LoxiLBResourceMapping(
                    octavia_id=r["octavia_id"],
                    project_id=r["project_id"],
                    octavia_resource_type=r["octavia_resource_type"],
                    service_name=r["service_name"],
                    vip=r.get("vip"),
                    port=r.get("port"),
                    original_protocol=r.get("original_protocol"),
                    loxilb_collapsed_protocol=r.get("loxilb_collapsed_protocol"),
                )
                for r in records
            ]
            session.add_all(orm_rows)
            session.commit()
            LOG.info(
                "loxilb:Atomic bulk insert committed %d legacy mappings",
                len(orm_rows),
            )
            return len(orm_rows)
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def insert_resource_mapping(
        self,
        octavia_id: str,
        project_id: str,
        octavia_resource_type: str,
        service_name: str,
        vip: str | None = None,
        port: int | None = None,
        original_protocol: str | None = None,
        loxilb_collapsed_protocol: str | None = None,
    ) -> None:
        """Insert a new resource mapping row (Phase 3 call-sites)."""
        # IN-NEW-02: session bound to None outside try; assignment inside.
        session: Session | None = None
        try:
            session = self._session_factory()
            row = LoxiLBResourceMapping(
                octavia_id=octavia_id,
                project_id=project_id,
                octavia_resource_type=octavia_resource_type,
                service_name=service_name,
                vip=vip,
                port=port,
                original_protocol=original_protocol,
                loxilb_collapsed_protocol=loxilb_collapsed_protocol,
            )
            session.add(row)
            session.commit()
            LOG.info(
                "loxilb:Created resource mapping octavia_id=%s service_name=%s",
                octavia_id,
                service_name,
            )
        except _DUPLICATE_KEY_ERRORS:
            # Bug #16 (M1 idempotency): the controller-worker wraps create_*
            # flows in @tenacity.retry(retry_if_exception_type(NoResultFound)).
            # Attempt 1 commits this mapping row, a later step raises
            # NoResultFound, the whole flow re-runs, and attempt 2's insert
            # hits the attempt-1 PK -> DBDuplicateEntry. The row already exists
            # with this PK, which IS the desired end-state, so treat the
            # duplicate-PK insert as an idempotent no-op success. Mirrors the
            # existing M1 guards at store.py:105-117 and
            # pool_driver.py _update_pool_metadata.
            if session is not None:
                session.rollback()
            LOG.info(
                "loxilb:Resource mapping octavia_id=%s service_name=%s already "
                "exists (idempotent no-op on retry)",
                octavia_id,
                service_name,
            )
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def query_by_vip_port_proto(
        self,
        vip: str,
        port: int,
        proto: str,
        session: Session | None = None,
    ) -> Optional["LoxiLBResourceMapping"]:
        """Return the first resource-mapping row for (vip, port, proto).

        Used by EXT-04 collision detection (D-06). Returns None if no row
        exists. Do NOT wrap in with_lb_locked — this is a read-only check;
        the caller decides whether to lock.

        WR-01 fix: accepts an optional ``session`` parameter. When a session
        is passed (e.g. the live session yielded by ``with_lb_locked``), the
        SELECT executes inside that session's transaction — within the FOR
        UPDATE lock window — so a concurrent first-time inserter cannot slip
        a new row in between the lock acquisition and this read.  When no
        session is supplied a fresh one is opened (preserving the prior
        behaviour for read-only callers that do not hold a lock).

        Args:
            vip: VIP address string (e.g. '192.168.1.10').
            port: Integer port number.
            proto: LoxiLB collapsed protocol string (e.g. 'tcp').
            session: Optional live Session to reuse (WR-01 fix). If None,
                a fresh session is opened and closed after the query.

        Returns:
            First matching LoxiLBResourceMapping row, or None.
        """
        stmt = (
            select(LoxiLBResourceMapping)
            .where(
                LoxiLBResourceMapping.vip == vip,
                LoxiLBResourceMapping.port == port,
                LoxiLBResourceMapping.loxilb_collapsed_protocol == proto,
            )
            .limit(1)
        )
        if session is not None:
            # WR-01 fix: execute inside the caller's locked session transaction.
            return session.execute(stmt).scalars().first()

        # IN-NEW-02: session bound to None outside try; assignment inside
        # so a factory exception surfaces the original RuntimeError instead
        # of UnboundLocalError / AttributeError from the finally block.
        owned_session: Session | None = None
        try:
            owned_session = self._session_factory()
            return owned_session.execute(stmt).scalars().first()
        finally:
            if owned_session is not None:
                owned_session.close()

    def get_by_octavia_id(self, octavia_id: str) -> str | None:
        """Return the service_name for the given Octavia UUID, or None.

        Used by StateReconciler.validate_resource_consistency to check whether
        a load-balancer has a LoxiLB mapping without accessing the old
        id_mapping_cache dict (CR-01 fix).

        Returns the scalar ``service_name`` (read while the session is open)
        rather than the ORM row: returning a detached row would raise
        ``DetachedInstanceError`` when the caller accesses any non-PK column
        after the session closes (CR-NEW-01 fix).

        Args:
            octavia_id: Octavia resource UUID (primary key of
                loxilb_resource_mapping).

        Returns:
            The matching row's ``service_name``, or None if not found.
        """
        session: Session | None = None
        try:
            session = self._session_factory()
            row = session.get(LoxiLBResourceMapping, octavia_id)
            # Read the attribute while the session is still open so the
            # returned value survives session.close() (expire_on_commit).
            return str(row.service_name) if row is not None else None
        finally:
            if session is not None:
                session.close()

    def count_all_mappings(self) -> int:
        """Return the total count of rows in loxilb_resource_mapping.

        Used by StateReconciler.create_reconciliation_report in place of
        len(id_mapping_cache) (CR-01 fix).

        Returns:
            Integer count of all mapping rows.
        """
        from sqlalchemy import func

        session: Session | None = None
        try:
            session = self._session_factory()
            result = session.execute(
                select(func.count()).select_from(LoxiLBResourceMapping)
            )
            return result.scalar_one()
        finally:
            if session is not None:
                session.close()

    def list_all_lb_mappings(self) -> list["LoxiLBResourceMapping"]:
        """Return all loadbalancer-type resource-mapping rows.

        Used by HeartbeatService to enumerate live LBs without importing
        octavia.db.repositories (A3 from RESEARCH.md).

        Returns:
            List of LoxiLBResourceMapping rows where
            octavia_resource_type == 'loadbalancer'.
        """
        # IN-NEW-02: session bound to None outside try; assignment inside.
        session: Session | None = None
        try:
            session = self._session_factory()
            return list(
                session.execute(
                    select(LoxiLBResourceMapping).where(
                        LoxiLBResourceMapping.octavia_resource_type == "loadbalancer"
                    )
                )
                .scalars()
                .all()
            )
        finally:
            if session is not None:
                session.close()

    def list_all_member_mappings(self) -> list["LoxiLBMemberMapping"]:
        """Return all member-mapping rows.

        #42: used by HeartbeatService to enumerate known members for per-member
        operating_status feedback, matching each by ``endpoint_ip`` against the
        live loxilb endpoint health. Like ``list_all_lb_mappings`` this avoids
        importing octavia.db.repositories. Rows are read while the session is
        open; ``member_id`` / ``endpoint_ip`` are usable after close because
        ``expire_on_commit`` does not expire eagerly-loaded scalars selected
        here (the caller only reads simple columns).
        """
        session: Session | None = None
        try:
            session = self._session_factory()
            return list(
                session.execute(select(LoxiLBMemberMapping)).scalars().all()
            )
        finally:
            if session is not None:
                session.close()

    def insert_member_mapping(
        self,
        member_id: str,
        octavia_pool_id: str,
        service_name: str,
        endpoint_ip: str,
        target_port: int,
        has_health_monitor: bool = True,
    ) -> None:
        """Insert a new member mapping row.

        #51: ``has_health_monitor`` records whether the member's pool had a
        health monitor at program time. It gates per-member operating_status
        feedback in HeartbeatService — an unmonitored member must stay
        NO_MONITOR and must NOT be flipped to ONLINE/ERROR from the loxilb
        endpoint state. Defaults to True so any caller that predates the
        argument (or cannot determine HM presence) keeps the prior monitored
        behaviour rather than silently suppressing feedback.
        """
        # IN-NEW-02: session bound to None outside try; assignment inside.
        session: Session | None = None
        try:
            session = self._session_factory()
            row = LoxiLBMemberMapping(
                member_id=member_id,
                octavia_pool_id=octavia_pool_id,
                service_name=service_name,
                endpoint_ip=endpoint_ip,
                target_port=target_port,
                has_health_monitor=has_health_monitor,
            )
            session.add(row)
            session.commit()
            LOG.info(
                "loxilb:Created member mapping member_id=%s pool_id=%s endpoint=%s:%d",
                member_id,
                octavia_pool_id,
                endpoint_ip,
                target_port,
            )
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def set_pool_has_health_monitor(
        self, octavia_pool_id: str, has_health_monitor: bool
    ) -> int:
        """#51: flip ``has_health_monitor`` for every member row of a pool.

        Called when a health monitor is added to (``True``) or removed from
        (``False``) a pool AFTER its members were already programmed, so the
        HeartbeatService's per-member feedback follows the monitor: members of
        a newly-monitored pool start reporting ONLINE/ERROR, and members of a
        pool whose HM was deleted fall back to NO_MONITOR (left untouched by
        the heartbeat).

        Returns the number of member rows updated (0 if the pool has no member
        mappings yet — the common HM-before-members ordering, which is then
        handled at member-create time via ``insert_member_mapping``).
        """
        session: Session | None = None
        try:
            session = self._session_factory()
            rows = (
                session.execute(
                    select(LoxiLBMemberMapping).where(
                        LoxiLBMemberMapping.octavia_pool_id == octavia_pool_id
                    )
                )
                .scalars()
                .all()
            )
            for row in rows:
                row.has_health_monitor = has_health_monitor
            session.commit()
            LOG.info(
                "loxilb:#51 set has_health_monitor=%s for %d member(s) "
                "pool_id=%s",
                has_health_monitor,
                len(rows),
                octavia_pool_id,
            )
            return len(rows)
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()

    def delete_resource_mapping(self, octavia_id: str) -> None:
        """Delete a resource mapping row by primary key (cascades to member rows).

        CR-W5-01 (REVIEW.md CR-01 Option B): the cleanup is wrapped in the
        same merge+flush+SELECT FOR UPDATE idiom that ``with_lb_locked`` uses
        (steps 1-2 of with_lb_locked, store.py:99-131). This makes
        delete_resource_mapping self-serializing against concurrent
        with_lb_locked acquirers for the same service_name — both will
        contend on the loxilb_lb_lock row lock and one will block until the
        other commits. With this fix, the documented multi-process
        interleave (02-VERIFICATION.md human_verification scenario 1)
        converges cleanly: B blocks on the FOR UPDATE until A commits; B
        proceeds; C and B serialize on the lock row with no orphan rows and
        no IntegrityError.

        WR-NEW-03 (02-VERIFICATION Anti-Patterns) cleanup: after deleting the
        mapping row, if NO other rows in ``loxilb_resource_mapping`` reference
        the same ``service_name``, also delete the matching ``loxilb_lb_lock``
        row. This keeps the lock-table size bounded by the live-LB count
        across CI / tempest workflows that create-and-delete many unique LBs.

        Why this is at the application layer rather than an ON DELETE CASCADE
        FK on the lock table: ``loxilb_resource_mapping.service_name`` is
        NOT unique by itself (multiple rows per LB — loadbalancer + listener
        + pool + healthmonitor — share service_name; only the composite
        ``(service_name, octavia_resource_type)`` is unique). FK targets
        require a UNIQUE column, so a CASCADE FK on service_name is not
        viable without breaking the multi-row data model documented in
        02-RESEARCH.md.
        """
        # IN-NEW-02: session bound to None outside try; assignment inside.
        session: Session | None = None
        try:
            session = self._session_factory()
            row = session.get(LoxiLBResourceMapping, octavia_id)
            if row is not None:
                # Snapshot the service_name BEFORE delete (after delete the
                # ORM detached instance may not retain attrs reliably).
                deleted_service_name = row.service_name

                # CR-W5-01 (Option B): acquire FOR UPDATE on the lock row
                # BEFORE walking the last-mapping check, so concurrent
                # with_lb_locked('svc') acquirers block here instead of
                # racing the cleanup. If the lock row doesn't exist yet
                # (e.g., a delete_resource_mapping that runs before any
                # with_lb_locked for this service), merge+flush it in so
                # the FOR UPDATE has a target. This is the SAME idiom as
                # with_lb_locked steps 1-2 (store.py:99-131).
                try:
                    session.merge(
                        LoxiLBLbLock(service_name=deleted_service_name)
                    )
                    session.flush()
                except _DUPLICATE_KEY_ERRORS:
                    # WR-W5-01 (REVIEW.md WR-01 fix; CR-W5-01 Option B
                    # context): concurrent first-time acquirer
                    # (with_lb_locked OR another delete_resource_mapping)
                    # beat us to a committed INSERT (or we lost the
                    # duplicate-PK check after the winner committed). Roll
                    # back our failed INSERT so the session is usable, then
                    # fall through to SELECT FOR UPDATE — the lock row is
                    # now guaranteed to exist (committed by the winner) and
                    # our FOR UPDATE will block on the winner's row lock if
                    # they are still inside their lock window.
                    session.rollback()
                session.execute(
                    select(LoxiLBLbLock)
                    .where(
                        LoxiLBLbLock.service_name == deleted_service_name
                    )
                    .with_for_update()  # SELECT ... FOR UPDATE — no-op on SQLite
                ).scalar_one()

                # WR-NEW-02 fix: the IntegrityError branch above may have
                # rolled back the session, expiring/detaching the `row`
                # loaded earlier. Re-fetch it (identity-map cheap when the
                # session was not rolled back) so session.delete() always
                # operates on a session-attached instance rather than
                # relying on implicit SA refresh of a stale object.
                row = session.get(LoxiLBResourceMapping, octavia_id)
                if row is not None:
                    session.delete(row)
                    session.flush()

                # WR-NEW-03 cleanup: if no other mapping row still references
                # this service_name, delete the lock row as well. The FOR
                # UPDATE acquired above serializes this cleanup against any
                # concurrent with_lb_locked / delete_resource_mapping for the
                # same service_name (CR-W5-01).
                #
                # WR-W5-02 cleanup: short-circuit on the first match — we only
                # care whether ANY remaining row references this service_name,
                # not how many. .limit(1) + projecting only octavia_id avoids
                # loading the full mapping row body. Returns None iff no row
                # remains.
                remaining = session.execute(
                    select(LoxiLBResourceMapping.octavia_id)
                    .where(
                        LoxiLBResourceMapping.service_name
                        == deleted_service_name
                    )
                    .limit(1)
                ).first()
                if remaining is None:
                    lock_row = session.get(
                        LoxiLBLbLock, deleted_service_name
                    )
                    if lock_row is not None:
                        session.delete(lock_row)
                        LOG.info(
                            "loxilb:Deleted orphan loxilb_lb_lock row "
                            "service_name=%s (last mapping removed)",
                            deleted_service_name,
                        )

                session.commit()
                LOG.info(
                    "loxilb:Deleted resource mapping octavia_id=%s", octavia_id
                )
            else:
                LOG.warning(
                    "loxilb:delete_resource_mapping: no row found for octavia_id=%s",
                    octavia_id,
                )
        except Exception:
            if session is not None:
                session.rollback()
            raise
        finally:
            if session is not None:
                session.close()
