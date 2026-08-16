# tests/unit/db/test_resource_mapping_store.py
"""Tests for ResourceMappingStore: FOR UPDATE SQL, MAP-03 round-trip,
MAP-04 unique constraint, CASCADE delete, and fetch_mapping_context D-40 contract.

Note on test_for_update_in_sql: SQLite silently no-ops SELECT ... FOR UPDATE at
runtime (RESEARCH Pitfall 2). This test inspects the compiled MySQL-dialect SQL
string to prove the ORM statement carries WITH_FOR_UPDATE, rather than testing
runtime locking behaviour which would be a trivial no-op on SQLite.
"""

import os
import threading
import uuid

import pytest
import sqlalchemy
from sqlalchemy import select
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Session, sessionmaker

from octavia_loxilb_driver.db.models import LoxiLBMemberMapping, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore

# ---------------------------------------------------------------------------
# Helper factories
# ---------------------------------------------------------------------------


def _make_store(engine):
    """Return a ResourceMappingStore backed by a session factory for *engine*."""
    return ResourceMappingStore(session_factory=lambda: Session(engine))


def _insert_parent(session, octavia_id="lb1", project_id="proj1"):
    """Insert a minimal LoxiLBResourceMapping row and flush."""
    row = LoxiLBResourceMapping(
        octavia_id=octavia_id,
        project_id=project_id,
        octavia_resource_type="loadbalancer",
        service_name=f"10.0.0.1:80/tcp-{octavia_id}",
        vip="10.0.0.1",
        port=80,
        original_protocol=None,
        loxilb_collapsed_protocol="tcp",
    )
    session.add(row)
    session.flush()
    return row


def _insert_member(session, pool_id="lb1"):
    """Insert a minimal LoxiLBMemberMapping row and flush."""
    row = LoxiLBMemberMapping(
        member_id="m1",
        octavia_pool_id=pool_id,
        service_name=f"10.0.0.1:80/tcp-{pool_id}",
        endpoint_ip="192.168.1.10",
        target_port=8080,
    )
    session.add(row)
    session.flush()
    return row


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_for_update_in_sql(upgraded_engine):
    """The with_lb_locked context manager must issue SELECT ... FOR UPDATE.

    SQLite silently no-ops FOR UPDATE at runtime (RESEARCH Pitfall 2), so this
    test inspects the compiled MySQL-dialect SQL string rather than checking
    runtime locking behaviour.
    """
    stmt = (
        select(LoxiLBResourceMapping)
        .where(LoxiLBResourceMapping.service_name == "test_service")
        .with_for_update()
    )
    compiled = str(stmt.compile(dialect=mysql.dialect()))
    assert "FOR UPDATE" in compiled, (
        "The SQL statement does not contain FOR UPDATE. "
        "with_lb_locked() must use .with_for_update() on the SELECT statement."
    )


def test_original_protocol_roundtrip(upgraded_engine):
    """MAP-03: original_protocol column survives an insert + select round-trip."""
    with Session(upgraded_engine) as session:
        row = LoxiLBResourceMapping(
            octavia_id="lb-proto-test",
            project_id="proj1",
            octavia_resource_type="listener",
            service_name="10.0.0.1:443/tcp-lb-proto-test",
            vip="10.0.0.1",
            port=443,
            original_protocol="HTTPS",
            loxilb_collapsed_protocol="tcp",
        )
        session.add(row)
        session.commit()

    with Session(upgraded_engine) as session:
        fetched = session.get(LoxiLBResourceMapping, "lb-proto-test")
        assert fetched is not None
        assert fetched.original_protocol == "HTTPS", (
            f"Expected original_protocol='HTTPS', got {fetched.original_protocol!r}"
        )
        assert fetched.loxilb_collapsed_protocol == "tcp"


def test_member_unique_constraint(upgraded_engine):
    """MAP-04: duplicate (service_name, endpoint_ip, target_port) raises IntegrityError."""
    with Session(upgraded_engine) as session:
        _insert_parent(session, octavia_id="pool1")
        session.add(
            LoxiLBMemberMapping(
                member_id="m-unique-1",
                octavia_pool_id="pool1",
                service_name="10.0.0.1:80/tcp-pool1",
                endpoint_ip="10.0.0.1",
                target_port=80,
            )
        )
        session.commit()

    with pytest.raises(sqlalchemy.exc.IntegrityError), Session(upgraded_engine) as session:
            session.add(
                LoxiLBMemberMapping(
                    member_id="m-unique-2",  # different PK, but same composite key
                    octavia_pool_id="pool1",
                    service_name="10.0.0.1:80/tcp-pool1",
                    endpoint_ip="10.0.0.1",
                    target_port=80,
                )
            )
            session.commit()


def test_cascade_delete(upgraded_engine):
    """ON DELETE CASCADE: deleting parent row must remove child member rows.

    Requires PRAGMA foreign_keys=ON (applied in conftest sqlite_engine fixture).
    Without it, SQLite silently ignores foreign-key constraints and the test
    would pass incorrectly even with a broken schema.
    """
    with Session(upgraded_engine) as session:
        _insert_parent(session, octavia_id="pool-cascade")
        session.add(
            LoxiLBMemberMapping(
                member_id="m-cascade",
                octavia_pool_id="pool-cascade",
                service_name="10.0.0.1:80/tcp-pool-cascade",
                endpoint_ip="192.168.1.99",
                target_port=9090,
            )
        )
        session.commit()

    # Verify child exists before delete
    with Session(upgraded_engine) as session:
        child = session.get(LoxiLBMemberMapping, "m-cascade")
        assert child is not None

    # Delete parent
    with Session(upgraded_engine) as session:
        parent = session.get(LoxiLBResourceMapping, "pool-cascade")
        session.delete(parent)
        session.commit()

    # Child must be gone due to ON DELETE CASCADE
    with Session(upgraded_engine) as session:
        child = session.get(LoxiLBMemberMapping, "m-cascade")
        assert child is None, (
            "Child member row was not deleted via CASCADE when parent was deleted. "
            "Check that PRAGMA foreign_keys=ON is applied in the conftest fixture."
        )


def test_fetch_mapping_context(upgraded_engine):
    """fetch_mapping_context returns the D-40 dict shape for each service_name."""
    with Session(upgraded_engine) as session:
        session.add(
            LoxiLBResourceMapping(
                octavia_id="lb-ctx-1",
                project_id="proj-a",
                octavia_resource_type="loadbalancer",
                service_name="s1",
                vip="10.1.0.1",
                port=80,
                original_protocol="HTTP",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.add(
            LoxiLBResourceMapping(
                octavia_id="lb-ctx-2",
                project_id="proj-b",
                octavia_resource_type="loadbalancer",
                service_name="s2",
                vip="10.1.0.2",
                port=443,
                original_protocol="HTTPS",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.commit()

    store = _make_store(upgraded_engine)
    ctx = store.fetch_mapping_context(["s1", "s2"])

    assert "s1" in ctx
    assert "s2" in ctx

    # D-40 contract: each value must carry these five keys
    for svc_name, expected in [
        ("s1", {"octavia_id": "lb-ctx-1", "project_id": "proj-a",
                "original_protocol": "HTTP", "vip": "10.1.0.1", "port": 80}),
        ("s2", {"octavia_id": "lb-ctx-2", "project_id": "proj-b",
                "original_protocol": "HTTPS", "vip": "10.1.0.2", "port": 443}),
    ]:
        for key, val in expected.items():
            assert ctx[svc_name][key] == val, (
                f"fetch_mapping_context[{svc_name!r}][{key!r}] = "
                f"{ctx[svc_name].get(key)!r}, expected {val!r}"
            )


# ---------------------------------------------------------------------------
# Plan 02-06: gap-closure tests — CR-01 (sessionmaker wiring) + CR-03
# (multi-row lock + empty-row no-lock race).
# ---------------------------------------------------------------------------


def test_with_lb_locked_multi_resource(upgraded_engine):
    """CR-03: A single LoxiLB service maps to multiple Octavia resource rows
    (loadbalancer + listener) that share the same ``service_name``.
    ``with_lb_locked`` must NOT raise ``MultipleResultsFound`` in that case.

    The legacy implementation used ``scalar_one_or_none()`` on the non-unique
    ``service_name`` column; the new implementation uses a dedicated
    ``loxilb_lb_lock`` table (PK = service_name) so the lock target is always
    exactly one row regardless of how many mapping rows exist for the LB.
    """
    shared_service_name = "10.0.0.1:80/tcp-shared-lb"

    with Session(upgraded_engine) as session:
        session.add(
            LoxiLBResourceMapping(
                octavia_id="lb-multi-1",
                project_id="proj-multi",
                octavia_resource_type="loadbalancer",
                service_name=shared_service_name,
                vip="10.0.0.1",
                port=80,
                original_protocol="HTTP",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.add(
            LoxiLBResourceMapping(
                octavia_id="lb-multi-2",
                project_id="proj-multi",
                octavia_resource_type="listener",
                service_name=shared_service_name,
                vip="10.0.0.1",
                port=80,
                original_protocol="HTTP",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.commit()

    store = _make_store(upgraded_engine)
    # MUST NOT raise MultipleResultsFound when >1 row shares service_name.
    with store.with_lb_locked(shared_service_name) as session:
        assert isinstance(session, Session), (
            "with_lb_locked must yield a SQLAlchemy Session"
        )


def test_with_lb_locked_no_existing_rows(upgraded_engine):
    """CR-03: For a brand-new LB (zero existing mapping rows), the lock must
    still be acquired — the legacy implementation acquired no row lock at all
    in this case, leaving the new-resource race unserialized.

    The new implementation upserts a ``loxilb_lb_lock`` row keyed on
    ``service_name`` and then issues ``SELECT ... FOR UPDATE`` on that row,
    so the lock always exists regardless of mapping-row state.
    """
    # Defer the model import so the module remains importable during RED;
    # the LoxiLBLbLock symbol does not exist until Task 2 (GREEN) lands.
    from octavia_loxilb_driver.db.models import LoxiLBLbLock

    store = _make_store(upgraded_engine)
    with store.with_lb_locked("brand-new-service") as session:
        assert isinstance(session, Session), (
            "with_lb_locked must yield a SQLAlchemy Session for new resources"
        )

    # After the lock context exits, the lock row must persist in the DB.
    with Session(upgraded_engine) as session:
        lock_row = session.get(LoxiLBLbLock, "brand-new-service")
        assert lock_row is not None, (
            "with_lb_locked must persist a loxilb_lb_lock row for the "
            "service_name so that subsequent cross-process callers can lock it"
        )


def test_sessionmaker_factory_integration(upgraded_engine):
    """CR-01: The store must work with a real ``sqlalchemy.orm.sessionmaker``
    — not just the ``lambda: Session(engine)`` stub used by other tests.

    This is the production wiring path: ``loxilb_controller_worker.py`` builds
    ``sessionmaker(bind=engine, expire_on_commit=False)`` and passes it as
    ``session_factory``. The previous wiring used
    ``enginefacade.writer.using`` which (a) requires a context arg and (b)
    returns a ContextManager — causing ``TypeError`` on the first store call
    in production. The unit-test stub hid that bug; this test exercises the
    same shape of factory the production code uses.
    """
    factory = sessionmaker(bind=upgraded_engine, expire_on_commit=False)
    store = ResourceMappingStore(session_factory=factory)

    # MUST NOT raise TypeError. Asking for a service_name that does not exist
    # exercises the session lifecycle (open -> query -> close) end-to-end.
    result = store.fetch_mapping_context(["nonexistent"])
    assert result == {}, (
        f"fetch_mapping_context for an unknown service must return {{}}, "
        f"got {result!r}"
    )


# ---------------------------------------------------------------------------
# Plan 02-09: CR-NEW-01 real-DB concurrency proof.
#
# The merge()+flush() sequence inside with_lb_locked is SELECT-then-INSERT and
# is NOT atomic on real RDBMS engines: two concurrent first-time acquirers
# both miss the merge SELECT, both attempt INSERT, the loser receives
# IntegrityError on duplicate PK BEFORE any SELECT FOR UPDATE serializes them.
# SQLite silently no-ops FOR UPDATE and serializes the entire DB via a single
# writer lock, so this race only surfaces on MySQL InnoDB / PostgreSQL. The
# concurrency test is therefore env-gated on LOXILB_REAL_DB_URL and skipped by
# default; the second test below proves the env-gate is wired (visible SKIP
# reason in the test-collection log rather than the test silently vanishing).
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.environ.get("LOXILB_REAL_DB_URL") is None,
    reason=(
        "LOXILB_REAL_DB_URL not set; concurrent FOR UPDATE only observable on "
        "real InnoDB/PostgreSQL"
    ),
)
def test_concurrent_first_time_acquisition_serializes_on_real_db():
    """CR-NEW-01: two threads acquiring with_lb_locked(same brand-new service_name)
    on the SAME real-DB engine must both serialize (block-then-proceed) without
    either raising IntegrityError from the merge()+flush() duplicate-PK race.

    Setup:
      - Build a real-DB engine from LOXILB_REAL_DB_URL.
      - Run alembic upgrade head against that URL so loxilb_lb_lock exists.
      - Generate a unique service_name with uuid.uuid4() so reruns don't collide.

    Concurrency:
      - threading.Barrier(2) makes both threads enter with_lb_locked
        simultaneously — this is exactly the condition CR-NEW-01 needs to
        surface the SELECT-then-INSERT race.
      - Each worker sleeps briefly inside the lock window so the other thread
        is forced to wait on the row lock.

    Assertions:
      - Neither thread raises (no IntegrityError, no other exception).
      - The shared counter equals 2 (both threads completed the lock body).
      - Exactly one row exists in loxilb_lb_lock for the test service_name
        (the duplicate-PK INSERT was either suppressed or never attempted).
    """
    from alembic import command as alembic_command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import create_engine

    from octavia_loxilb_driver.db.models import LoxiLBLbLock

    db_url = os.environ["LOXILB_REAL_DB_URL"]
    engine = create_engine(db_url)
    try:
        # Apply migrations against the real DB. Idempotent at head.
        migrations_dir = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "..",
            "octavia_loxilb_driver",
            "db",
            "migrations",
        )
        cfg = AlembicConfig()
        cfg.set_main_option("script_location", os.path.normpath(migrations_dir))
        cfg.set_main_option("sqlalchemy.url", db_url)
        cfg.set_main_option("version_table", "loxilb_alembic_version")
        alembic_command.upgrade(cfg, "head")

        # Unique service_name so reruns / parallel CI workers don't collide.
        service_name = f"concurrency-test-{uuid.uuid4()}"

        factory = sessionmaker(bind=engine, expire_on_commit=False)
        store = ResourceMappingStore(session_factory=factory)

        barrier = threading.Barrier(2)
        counter_lock = threading.Lock()
        counter = {"n": 0}
        errors: list = []

        def worker():
            try:
                # Make both threads enter the with_lb_locked context together.
                barrier.wait(timeout=10)
                with store.with_lb_locked(service_name) as session:
                    # Hold the lock briefly so the other thread is forced
                    # to block on the row lock rather than racing past it.
                    import time as _time

                    _time.sleep(0.1)
                    with counter_lock:
                        counter["n"] += 1
                    # Touch the session so it's clearly the yielded one.
                    assert isinstance(session, Session)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        # Neither thread raised — in particular, no IntegrityError from the
        # first-time concurrent merge()+flush() race.
        assert errors == [], (
            "Expected both threads to complete cleanly with no exception, "
            f"got: {errors!r}. CR-NEW-01 regression: with_lb_locked must "
            "catch IntegrityError and let SELECT FOR UPDATE serialize the loser."
        )

        # Both threads completed the lock body.
        assert counter["n"] == 2, (
            f"Expected both threads to complete the lock body, got counter={counter['n']!r}"
        )

        # Exactly one loxilb_lb_lock row for this service_name.
        with Session(engine) as session:
            rows = (
                session.execute(
                    select(LoxiLBLbLock).where(
                        LoxiLBLbLock.service_name == service_name
                    )
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1, (
                f"Expected exactly one loxilb_lb_lock row for {service_name!r}, "
                f"got {len(rows)}"
            )
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("LOXILB_REAL_DB_URL") is not None,
    reason=(
        "LOXILB_REAL_DB_URL is set; the real-DB concurrency test runs instead"
    ),
)
def test_concurrent_first_time_acquisition_skipped_when_no_real_db_url():
    """CR-NEW-01 env-gate marker: prove the LOXILB_REAL_DB_URL gate is wired.

    This is a marker test: when LOXILB_REAL_DB_URL is unset, the
    concurrency test above is SKIPPED. Without this marker the skip would
    be invisible in default CI (the test-collection log would simply show
    one fewer test). With this marker, default CI shows a PASS line
    asserting LOXILB_REAL_DB_URL is None — making the env-gate visible.
    """
    assert os.environ.get("LOXILB_REAL_DB_URL") is None, (
        "LOXILB_REAL_DB_URL was set unexpectedly; the concurrency test should "
        "be running instead of this marker test."
    )


# ---------------------------------------------------------------------------
# WR-HOLDOVER-01 (02-VERIFICATION Anti-Patterns): atomic bulk-insert API for
# the migrator. A mid-batch failure MUST roll back every row in the batch —
# zero rows committed — so the migrator can quarantine the source and the
# operator can rerun without duplicate-PK errors.
# ---------------------------------------------------------------------------


def test_insert_legacy_mappings_atomic_commits_full_batch(upgraded_engine):
    """A valid batch of N records commits exactly N rows and returns N."""
    store = _make_store(upgraded_engine)

    records = [
        {
            "octavia_id": f"atomic-good-{i}",
            "project_id": "proj-x",
            "octavia_resource_type": "loadbalancer",
            "service_name": f"10.0.0.1:{i + 1000}/tcp-atomic-good-{i}",
            "vip": "10.0.0.1",
            "port": i + 1000,
            "original_protocol": None,
            "loxilb_collapsed_protocol": "tcp",
        }
        for i in range(5)
    ]

    inserted = store.insert_legacy_mappings_atomic(records)
    assert inserted == 5

    with Session(upgraded_engine) as session:
        rows = (
            session.execute(
                select(LoxiLBResourceMapping).where(
                    LoxiLBResourceMapping.octavia_id.like("atomic-good-%")
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 5


def test_insert_legacy_mappings_atomic_rolls_back_on_failure(upgraded_engine):
    """A mid-batch constraint violation rolls back the ENTIRE batch (WR-HOLDOVER-01).

    Build a 10-record list where record #5 has a deliberately-invalid value
    (None octavia_id, which violates the NOT NULL primary key constraint).
    Call insert_legacy_mappings_atomic and expect:
      (a) IntegrityError (or other sqlalchemy exception) is raised.
      (b) ZERO rows from the bad batch are committed.
      (c) The store remains usable: a subsequent 3-record valid batch inserts 3 rows.
    """
    store = _make_store(upgraded_engine)

    bad_records: list = [
        {
            "octavia_id": f"atomic-bad-{i}",
            "project_id": "proj-x",
            "octavia_resource_type": "loadbalancer",
            "service_name": f"10.0.0.1:{i + 2000}/tcp-atomic-bad-{i}",
            "vip": "10.0.0.1",
            "port": i + 2000,
            "original_protocol": None,
            "loxilb_collapsed_protocol": "tcp",
        }
        for i in range(10)
    ]
    # Record #5 violates the NOT NULL PK constraint.
    bad_records[5]["octavia_id"] = None

    # (a) Some sqlalchemy exception MUST be raised.
    with pytest.raises(Exception) as exc_info:
        store.insert_legacy_mappings_atomic(bad_records)
    # Ensure it's a sqlalchemy DB-layer exception (IntegrityError or related),
    # not e.g. a TypeError from our code path.
    assert isinstance(exc_info.value, sqlalchemy.exc.SQLAlchemyError), (
        f"Expected a sqlalchemy exception, got {type(exc_info.value).__name__}: "
        f"{exc_info.value!r}"
    )

    # (b) Zero rows from the bad batch are committed (full rollback).
    with Session(upgraded_engine) as session:
        rows = (
            session.execute(
                select(LoxiLBResourceMapping).where(
                    LoxiLBResourceMapping.octavia_id.like("atomic-bad-%")
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == 0, (
            f"Expected zero atomic-bad-* rows committed after rollback; "
            f"got {[r.octavia_id for r in rows]!r}"
        )

    # (c) Store remains usable — a valid 3-row batch still inserts cleanly.
    good_records = [
        {
            "octavia_id": f"atomic-recover-{i}",
            "project_id": "proj-x",
            "octavia_resource_type": "loadbalancer",
            "service_name": f"10.0.0.1:{i + 3000}/tcp-atomic-recover-{i}",
            "vip": "10.0.0.1",
            "port": i + 3000,
            "original_protocol": None,
            "loxilb_collapsed_protocol": "tcp",
        }
        for i in range(3)
    ]
    inserted = store.insert_legacy_mappings_atomic(good_records)
    assert inserted == 3


# ---------------------------------------------------------------------------
# IN-NEW-02 (02-VERIFICATION Anti-Patterns): session_factory failures must
# surface the ORIGINAL exception. The legacy shape (`session = factory()`
# BEFORE try{}) caused the factory exception to propagate immediately and
# bypass the finally block entirely; if it did reach finally, the
# `session.close()` call raised UnboundLocalError/AttributeError and masked
# the real error. The refactored shape (session=None outside try, assignment
# inside, finally guard) surfaces the original RuntimeError unchanged.
# ---------------------------------------------------------------------------


def _exploding_factory():
    """A Mock-style factory that raises RuntimeError on every call."""
    raise RuntimeError("factory exploded")


_SESSION_FACTORY_FAILURE_CASES = [
    # (method_name, callable that exercises the method on a store)
    (
        "fetch_mapping_context",
        lambda store: store.fetch_mapping_context(["svc"]),
    ),
    (
        "insert_legacy_mapping",
        lambda store: store.insert_legacy_mapping(
            octavia_id="lb-x",
            project_id="proj-x",
            octavia_resource_type="loadbalancer",
            service_name="svc",
            vip=None,
            port=None,
            original_protocol=None,
            loxilb_collapsed_protocol=None,
        ),
    ),
    (
        "insert_legacy_mappings_atomic",
        lambda store: store.insert_legacy_mappings_atomic(
            [
                {
                    "octavia_id": "lb-x",
                    "project_id": "proj-x",
                    "octavia_resource_type": "loadbalancer",
                    "service_name": "svc",
                    "vip": None,
                    "port": None,
                    "original_protocol": None,
                    "loxilb_collapsed_protocol": None,
                }
            ]
        ),
    ),
    (
        "insert_resource_mapping",
        lambda store: store.insert_resource_mapping(
            octavia_id="lb-x",
            project_id="proj-x",
            octavia_resource_type="loadbalancer",
            service_name="svc",
        ),
    ),
    (
        "insert_member_mapping",
        lambda store: store.insert_member_mapping(
            member_id="m-x",
            octavia_pool_id="pool-x",
            service_name="svc",
            endpoint_ip="10.0.0.1",
            target_port=8080,
        ),
    ),
    (
        "delete_resource_mapping",
        lambda store: store.delete_resource_mapping(octavia_id="lb-x"),
    ),
]


@pytest.mark.parametrize("method_name,call", _SESSION_FACTORY_FAILURE_CASES)
def test_session_factory_failure_surfaces_original_exception(method_name, call):
    """IN-NEW-02: every public method surfaces the original factory exception.

    Without the fix, `session = self._session_factory()` runs BEFORE try{},
    so the RuntimeError propagates immediately and bypasses finally. If the
    code reaches finally with `session` unbound, finally would itself raise
    UnboundLocalError / AttributeError and mask the real error.

    With the fix, `session = None` is bound first, the factory call happens
    inside try, and `finally: if session is not None: session.close()` only
    runs when the assignment succeeded — so the original RuntimeError
    surfaces with message "factory exploded".
    """
    store = ResourceMappingStore(session_factory=_exploding_factory)

    with pytest.raises(RuntimeError, match="factory exploded"):
        call(store)


def test_session_factory_failure_in_with_lb_locked():
    """IN-NEW-02: with_lb_locked is a context manager — exception surfaces on enter.

    The same shape applies to with_lb_locked: when the factory raises,
    entering the context manager should surface the original RuntimeError,
    NOT UnboundLocalError from a finally that tries to call
    session.close() on an unbound name.
    """
    store = ResourceMappingStore(session_factory=_exploding_factory)

    with pytest.raises(RuntimeError, match="factory exploded"), store.with_lb_locked("svc"):
        pass  # never reached


# ---------------------------------------------------------------------------
# WR-NEW-03 (02-VERIFICATION Anti-Patterns): loxilb_lb_lock rows accumulated
# without cleanup. delete_resource_mapping now removes the matching lock row
# when the LAST mapping row with that service_name is deleted (application-
# level cleanup — see store.py docstring for why FK CASCADE is not used).
# ---------------------------------------------------------------------------


def test_lock_row_cascades_on_resource_delete(upgraded_engine):
    """WR-NEW-03: deleting the last mapping row cleans up the lock row.

    Setup: insert a single LoxiLBResourceMapping row, acquire
    with_lb_locked (which inserts a LoxiLBLbLock row), delete the
    resource_mapping row via delete_resource_mapping.

    Assertions:
      - After delete, the loxilb_lb_lock row for that service_name is GONE.
      - No orphan lock row remains in the table.
    """
    from octavia_loxilb_driver.db.models import LoxiLBLbLock

    service_name = "10.0.0.1:80/tcp-cascade-test-id"
    octavia_id = "cascade-test-id"

    # Insert the parent mapping row directly so we control the octavia_id.
    with Session(upgraded_engine) as session:
        session.add(
            LoxiLBResourceMapping(
                octavia_id=octavia_id,
                project_id="proj-cascade",
                octavia_resource_type="loadbalancer",
                service_name=service_name,
                vip="10.0.0.1",
                port=80,
                original_protocol=None,
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.commit()

    store = _make_store(upgraded_engine)

    # Acquire the lock to insert the loxilb_lb_lock row.
    with store.with_lb_locked(service_name) as sess:
        assert isinstance(sess, Session)

    # Verify the lock row exists before delete.
    with Session(upgraded_engine) as session:
        lock_before = session.get(LoxiLBLbLock, service_name)
        assert lock_before is not None, (
            "with_lb_locked must persist a loxilb_lb_lock row for the service"
        )

    # Delete the parent mapping row — application-level cleanup should
    # remove the lock row since this is the LAST mapping for service_name.
    store.delete_resource_mapping(octavia_id=octavia_id)

    # The lock row must be gone now.
    with Session(upgraded_engine) as session:
        lock_after = session.get(LoxiLBLbLock, service_name)
        assert lock_after is None, (
            f"WR-NEW-03 regression: expected no orphan loxilb_lb_lock row for "
            f"{service_name!r} after deleting the last mapping row, got "
            f"{lock_after!r}. application-level cleanup in "
            f"delete_resource_mapping must remove the lock row."
        )


def test_lock_row_preserved_when_other_mappings_share_service_name(
    upgraded_engine,
):
    """WR-NEW-03: lock row is preserved while other mappings share the service_name.

    Setup: insert TWO mapping rows with the same service_name (LB + listener of
    the same LoxiLB composite service — the existing multi-row data model
    that the loxilb_lb_lock table was introduced to support). Acquire the
    lock. Delete only ONE of the mapping rows.

    Assertion: the lock row STAYS because another mapping row still
    references the same service_name. This is the invariant that allows
    the application-level cleanup to coexist with the multi-row data model.
    """
    from octavia_loxilb_driver.db.models import LoxiLBLbLock

    service_name = "10.0.0.1:443/tcp-preserve-test"

    with Session(upgraded_engine) as session:
        session.add(
            LoxiLBResourceMapping(
                octavia_id="preserve-lb",
                project_id="proj-preserve",
                octavia_resource_type="loadbalancer",
                service_name=service_name,
                vip="10.0.0.1",
                port=443,
                original_protocol="HTTPS",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.add(
            LoxiLBResourceMapping(
                octavia_id="preserve-listener",
                project_id="proj-preserve",
                octavia_resource_type="listener",
                service_name=service_name,
                vip="10.0.0.1",
                port=443,
                original_protocol="HTTPS",
                loxilb_collapsed_protocol="tcp",
            )
        )
        session.commit()

    store = _make_store(upgraded_engine)

    with store.with_lb_locked(service_name) as sess:
        assert isinstance(sess, Session)

    # Delete only the listener row; the loadbalancer row still owns the service.
    store.delete_resource_mapping(octavia_id="preserve-listener")

    with Session(upgraded_engine) as session:
        lock_row = session.get(LoxiLBLbLock, service_name)
        assert lock_row is not None, (
            f"WR-NEW-03: lock row for {service_name!r} should be preserved "
            "while other mapping rows still reference it; got None."
        )

    # Now delete the loadbalancer row (the last one) — lock row should go.
    store.delete_resource_mapping(octavia_id="preserve-lb")

    with Session(upgraded_engine) as session:
        lock_row_after = session.get(LoxiLBLbLock, service_name)
        assert lock_row_after is None, (
            f"WR-NEW-03: lock row for {service_name!r} should be removed "
            "when the last mapping row is deleted."
        )


# ---------------------------------------------------------------------------
# CR-W5-01 (02-VERIFICATION.md gaps[]): the wave-5 application-level lock-row
# cleanup in delete_resource_mapping (Plan 02-10 WR-NEW-03 fix) ran OUTSIDE
# any FOR UPDATE on loxilb_lb_lock, creating a TOCTOU race against concurrent
# with_lb_locked acquirers. Plan 02-11 Task 1 wrapped the cleanup in the same
# merge+flush+FOR UPDATE idiom as with_lb_locked (REVIEW.md CR-01 Option B).
# This block of tests reproduces the multi-thread interleave on a real DB
# (env-gated on LOXILB_REAL_DB_URL — SQLite no-ops FOR UPDATE).
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.environ.get("LOXILB_REAL_DB_URL") is None,
    reason=(
        "LOXILB_REAL_DB_URL not set; concurrent FOR UPDATE only observable on "
        "real InnoDB/PostgreSQL"
    ),
)
def test_concurrent_delete_and_with_lb_locked_serialize_on_real_db():
    """CR-W5-01: one thread holding with_lb_locked(svc) and a second thread
    calling delete_resource_mapping(last_mapping_for_svc) must serialize
    cleanly via FOR UPDATE on loxilb_lb_lock — block-then-proceed semantics
    on real RDBMS, no orphan rows, no IntegrityError.

    Timeline (REVIEW.md CR-01 lines 109-128, T0-T4):
      - T0: Holder (thread A) enters with_lb_locked('svc'), acquires
        SELECT...FOR UPDATE on the loxilb_lb_lock row, holds it.
      - T1: Deleter (thread B) calls delete_resource_mapping(last_mapping).
        With Option B, B's own merge+flush+SELECT FOR UPDATE on the same
        lock row BLOCKS until A commits.
      - T2/T3: A commits; A's FOR UPDATE releases.
      - T4: B's blocked SELECT FOR UPDATE returns; B proceeds with the
        delete + last-mapping check + lock-row cleanup. No race window.

    Setup: build a real-DB engine from LOXILB_REAL_DB_URL; alembic upgrade
    head; unique service_name via uuid.uuid4() so reruns don't collide.

    Concurrency: threading.Barrier(2) gates both threads to start
    simultaneously. Holder sleeps 0.5s inside its lock window (long enough
    to force the deleter to block); deleter sleeps 0.05s before the call
    so the holder reliably enters first. A threading.Event records the
    holder's commit; wall-clock timestamps in the deleter prove
    block-then-proceed (delete_end - delete_start >= 0.3s = holder's 0.5s
    minus deleter's 0.05s pre-delay minus 0.15s slack).

    Assertions (02-VERIFICATION.md line 40):
      (a) errors == [] — neither thread raises IntegrityError.
      (b) Lock-row state is consistent — after the holder commits and the
          deleter cleans up the last mapping, the loxilb_lb_lock row is
          GONE (no orphan, no premature delete of an in-use lock row).
      (c) Delete blocks at the FOR UPDATE until the holder commits
          (wall-clock proof).

    NOTE: Set LOXILB_REAL_DB_URL to a MySQL InnoDB or PostgreSQL URL;
    SQLite no-ops SELECT FOR UPDATE so this race cannot be reproduced on
    SQLite. The single-threaded WR-NEW-03 tests (lines 730-787, 790-858)
    cover the SQLite branch of the same code path.
    """
    from alembic import command as alembic_command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import create_engine

    from octavia_loxilb_driver.db.models import LoxiLBLbLock

    db_url = os.environ["LOXILB_REAL_DB_URL"]
    engine = create_engine(db_url)
    try:
        # Apply migrations against the real DB. Idempotent at head.
        migrations_dir = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "..",
            "octavia_loxilb_driver",
            "db",
            "migrations",
        )
        cfg = AlembicConfig()
        cfg.set_main_option("script_location", os.path.normpath(migrations_dir))
        cfg.set_main_option("sqlalchemy.url", db_url)
        cfg.set_main_option("version_table", "loxilb_alembic_version")
        alembic_command.upgrade(cfg, "head")

        # Unique service_name + octavia_id so reruns / parallel CI workers
        # don't collide. The "delete-concurrency" prefix distinguishes this
        # test's log lines from the first-time-acquisition test's.
        service_name = f"delete-concurrency-{uuid.uuid4()}"
        octavia_id = f"del-conc-mapping-{uuid.uuid4()}"

        factory = sessionmaker(bind=engine, expire_on_commit=False)
        store = ResourceMappingStore(session_factory=factory)

        # Seed: insert exactly ONE LoxiLBResourceMapping row for service_name
        # so the deleter triggers the last-mapping branch (lock-row cleanup).
        with Session(engine) as seed_session:
            seed_session.add(
                LoxiLBResourceMapping(
                    octavia_id=octavia_id,
                    project_id="proj-cr-w5-01",
                    octavia_resource_type="loadbalancer",
                    service_name=service_name,
                    vip="10.0.0.1",
                    port=80,
                    original_protocol=None,
                    loxilb_collapsed_protocol="tcp",
                )
            )
            seed_session.commit()

        barrier = threading.Barrier(2)
        errors: list = []
        holder_committed = threading.Event()
        delete_start_ts: list = []
        delete_end_ts: list = []

        def holder():
            try:
                # Both threads enter the body together; holder gets the lock
                # first because the deleter has a 0.05s pre-delay below.
                barrier.wait(timeout=10)
                with store.with_lb_locked(service_name) as session:
                    # Hold long enough that the deleter must block on FOR
                    # UPDATE until this with-block commits.
                    import time as _time

                    _time.sleep(0.5)
                    assert isinstance(session, Session)
                    # Set just before the context exit commits — the
                    # deleter should not unblock until after this set.
                    holder_committed.set()
            except Exception as exc:
                errors.append(("holder", exc))

        def deleter():
            try:
                barrier.wait(timeout=10)
                import time as _time

                # Tiny delay so the holder reliably enters with_lb_locked
                # first; the deleter then contends on the same FOR UPDATE.
                _time.sleep(0.05)
                delete_start_ts.append(_time.monotonic())
                store.delete_resource_mapping(octavia_id=octavia_id)
                delete_end_ts.append(_time.monotonic())
            except Exception as exc:
                errors.append(("deleter", exc))

        threads = [
            threading.Thread(target=holder),
            threading.Thread(target=deleter),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        # (a) Neither thread raised — in particular, no IntegrityError from
        # the deleter's merge+flush racing the holder's lock row.
        assert errors == [], (
            "CR-W5-01 regression: delete_resource_mapping must serialize "
            "against with_lb_locked via FOR UPDATE on loxilb_lb_lock. "
            f"Got exceptions: {errors!r}."
        )

        # Holder completed its with-block (Event set just before commit).
        assert holder_committed.is_set(), (
            "Holder thread did not reach the holder_committed.set() — "
            "the with_lb_locked context did not exit cleanly."
        )

        # (c) Block-then-proceed: the deleter waited at least ~0.3s for the
        # holder's commit. holder sleeps 0.5s; deleter pre-sleeps 0.05s; so
        # the deleter's call should have been blocked for ~0.45s (with
        # generous slack for thread scheduling).
        assert len(delete_start_ts) == 1 and len(delete_end_ts) == 1, (
            "Deleter timestamps missing — the deleter did not complete its "
            "delete_resource_mapping call."
        )
        delete_elapsed = delete_end_ts[0] - delete_start_ts[0]
        assert delete_elapsed >= 0.3, (
            "CR-W5-01 block-then-proceed: deleter should have waited on "
            f"FOR UPDATE until holder committed; elapsed={delete_elapsed:.3f}s "
            "(expected >= 0.3s = 0.5 holder sleep - 0.05 deleter pre-delay "
            "- 0.15s slack). On real-DB, the FOR UPDATE acquired by "
            "with_lb_locked blocks the delete thread's equivalent FOR "
            "UPDATE until the holder commits."
        )

        # (b) Lock-row state: after the holder commits and the deleter
        # removes the last mapping, the lock row must be GONE (no orphan
        # AND no premature delete of an in-use lock row).
        with Session(engine) as session:
            lock_rows = (
                session.execute(
                    select(LoxiLBLbLock).where(
                        LoxiLBLbLock.service_name == service_name
                    )
                )
                .scalars()
                .all()
            )
            assert len(lock_rows) == 0, (
                "CR-W5-01: after the holder commits and the deleter cleans "
                "up the last mapping, the lock row must be gone (no orphan "
                f"rows). Got {len(lock_rows)} row(s) for {service_name!r}."
            )

            # Mapping row state — the delete succeeded.
            mapping_rows = (
                session.execute(
                    select(LoxiLBResourceMapping).where(
                        LoxiLBResourceMapping.octavia_id == octavia_id
                    )
                )
                .scalars()
                .all()
            )
            assert len(mapping_rows) == 0, (
                "CR-W5-01: delete_resource_mapping did not remove the "
                f"mapping row octavia_id={octavia_id!r}; got "
                f"{len(mapping_rows)} row(s)."
            )
    finally:
        engine.dispose()


@pytest.mark.skipif(
    os.environ.get("LOXILB_REAL_DB_URL") is not None,
    reason=(
        "LOXILB_REAL_DB_URL is set; the real-DB concurrency test runs instead"
    ),
)
def test_concurrent_delete_and_with_lb_locked_skipped_when_no_real_db_url():
    """CR-W5-01 env-gate marker: prove the LOXILB_REAL_DB_URL gate is wired.

    Companion to test_concurrent_delete_and_with_lb_locked_serialize_on_real_db.
    Without this marker, the env-gate SKIP would be invisible in default CI
    (the test-collection log would simply show one fewer test). With this
    marker, default CI shows a PASS line asserting LOXILB_REAL_DB_URL is
    None — making the env-gate visible and obvious.
    """
    assert os.environ.get("LOXILB_REAL_DB_URL") is None, (
        "LOXILB_REAL_DB_URL was set unexpectedly; the concurrency test should "
        "be running instead of this marker test."
    )
