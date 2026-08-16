# tests/unit/db/test_migrator.py
"""MAP-02 acceptance tests -- opt-in JSON->DB migrator (D-45..D-47)."""

import contextlib
import json
import re

import pytest
from oslo_config import cfg
from sqlalchemy import select
from sqlalchemy.orm import Session

from octavia_loxilb_driver.db.exceptions import MigrationError
from octavia_loxilb_driver.db.migrator import migrate_legacy_json_if_present
from octavia_loxilb_driver.db.models import LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore

CONF = cfg.CONF

# ---------------------------------------------------------------------------
# Config registration fixture
# ---------------------------------------------------------------------------

_LOXILB_GROUP = cfg.OptGroup(name="loxilb", title="LoxiLB Driver Configuration")

_MIGRATOR_OPTS = [
    cfg.StrOpt(
        "id_mapping_storage_path",
        default="/var/lib/octavia/loxilb_id_mappings.json",
        help="Legacy JSON mapping file path (migrator source).",
    ),
    cfg.BoolOpt(
        "migrate_legacy_mappings",
        default=False,
        help="Opt-in flag to run one-shot JSON->DB migration.",
    ),
]


@pytest.fixture(autouse=True)
def _register_loxilb_config():
    """Ensure [loxilb] config group and migrator options are registered before each test.

    Uses idempotent registration (oslo_config silently ignores duplicate registrations).
    """
    with contextlib.suppress(cfg.DuplicateOptError):
        CONF.register_group(_LOXILB_GROUP)
    for opt in _MIGRATOR_OPTS:
        with contextlib.suppress(cfg.DuplicateOptError):
            CONF.register_opt(opt, group="loxilb")
    yield
    # Clear overrides after each test so state does not bleed between tests
    for opt_name in ("migrate_legacy_mappings", "id_mapping_storage_path"):
        with contextlib.suppress(Exception):
            CONF.clear_override(opt_name, group="loxilb")


# ---------------------------------------------------------------------------
# Helper factories
# ---------------------------------------------------------------------------


def _make_store(engine):
    """Return a ResourceMappingStore backed by a session factory for *engine*."""
    return ResourceMappingStore(session_factory=lambda: Session(engine))


def _row_count(engine):
    """Return the current row count of loxilb_resource_mapping."""
    with Session(engine) as session:
        rows = session.execute(select(LoxiLBResourceMapping)).scalars().all()
        return len(rows)


def _valid_legacy_json():
    """Return a dict representing 3 records + the _storage_path sentinel.

    Shape per RESEARCH §Runtime State Inventory:
      {
        "<octavia_id>": {
          "loxilb_id": "<service_key>",
          "resource_type": "loadbalancer"|"listener"|"pool"|"healthmonitor",
          "metadata": {"external_ip": "...", "port": <int>, "protocol": "...", ...}
        },
        "_storage_path": "<path>"  # sentinel — must be skipped
      }
    """
    return {
        "lb-uuid-001": {
            "loxilb_id": "10.0.0.1:80/tcp-lb-uuid-001",
            "resource_type": "loadbalancer",
            "metadata": {
                "external_ip": "10.0.0.1",
                "port": 80,
                "protocol": "tcp",
                "project_id": "proj-001",
            },
        },
        "listener-uuid-002": {
            "loxilb_id": "10.0.0.1:443/tcp-listener-uuid-002",
            "resource_type": "listener",
            "metadata": {
                "external_ip": "10.0.0.1",
                "port": 443,
                "protocol": "tcp",
                "project_id": "proj-001",
            },
        },
        "pool-uuid-003": {
            "loxilb_id": "10.0.0.1:80/tcp-pool-uuid-003",
            "resource_type": "pool",
            "metadata": {
                "external_ip": "10.0.0.1",
                "port": 80,
                "protocol": "tcp",
                "project_id": "proj-001",
            },
        },
        "_storage_path": "/var/lib/octavia/loxilb_id_mappings.json",
    }


# ---------------------------------------------------------------------------
# T-02-05: test_disabled_noop
# ---------------------------------------------------------------------------


def test_disabled_noop(upgraded_engine, tmp_path):
    """Migrator is a no-op when migrate_legacy_mappings=False (T-02-05 mitigation).

    Verifies:
    (a) No rows are inserted into loxilb_resource_mapping.
    (b) The source file is NOT renamed — still exists at its original path.
    """
    # Create a valid JSON file so we know the guard fires BEFORE file I/O
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(_valid_legacy_json()))

    CONF.set_override("migrate_legacy_mappings", False, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)
    migrate_legacy_json_if_present(store)

    # (a) No rows inserted
    assert _row_count(upgraded_engine) == 0

    # (b) Source file still exists at original path (not renamed)
    assert source.exists()


# ---------------------------------------------------------------------------
# T-02-05: test_happy_path
# ---------------------------------------------------------------------------


def test_happy_path(upgraded_engine, tmp_path):
    """Happy-path migration inserts exactly 3 rows, skipping _storage_path sentinel.

    Verifies:
    (a) 3 rows in loxilb_resource_mapping after the call.
    (b) The _storage_path sentinel is SKIPPED (4 keys in JSON, only 3 records).
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(_valid_legacy_json()))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)
    migrate_legacy_json_if_present(store)

    # (a) exactly 3 rows — not 4 (sentinel skipped)
    assert _row_count(upgraded_engine) == 3

    # (b) Confirm octavia IDs present
    with Session(upgraded_engine) as session:
        rows = session.execute(select(LoxiLBResourceMapping)).scalars().all()
        octavia_ids = {r.octavia_id for r in rows}
    assert octavia_ids == {"lb-uuid-001", "listener-uuid-002", "pool-uuid-003"}


# ---------------------------------------------------------------------------
# D-46: test_rename_after_success
# ---------------------------------------------------------------------------


def test_rename_after_success(upgraded_engine, tmp_path):
    """After a successful migration the source file is renamed to *.migrated-*.json.bak.

    Verifies:
    (a) Source file does NOT exist at its original path after the call.
    (b) A renamed file matching *.migrated-<UTC-ISO-ts>.json.bak exists in the same dir.
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(_valid_legacy_json()))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)
    migrate_legacy_json_if_present(store)

    # (a) Source no longer at original path
    assert not source.exists()

    # (b) A .migrated-*.json.bak file exists in tmp_path
    bak_pattern = re.compile(r"loxilb_id_mappings\.json\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    bak_files = [f for f in tmp_path.iterdir() if bak_pattern.search(f.name)]
    assert len(bak_files) == 1, (
        f"Expected exactly 1 .migrated-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )


# ---------------------------------------------------------------------------
# D-46: test_rerun_idempotent
# ---------------------------------------------------------------------------


def test_rerun_idempotent(upgraded_engine, tmp_path):
    """Second call is a no-op because the source file was renamed on first call.

    Verifies:
    (a) Still only 3 rows after the second call (no duplicates).
    (b) The .bak file is untouched (not renamed again).
    (c) No exception raised on the second call.
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(_valid_legacy_json()))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # First call — migrates and renames
    migrate_legacy_json_if_present(store)
    assert _row_count(upgraded_engine) == 3
    assert not source.exists()

    # Second call — source file no longer exists at the original path; should no-op
    migrate_legacy_json_if_present(store)

    # (a) Row count unchanged
    assert _row_count(upgraded_engine) == 3

    # (b) No new .migrated-*.json.bak file created on second run
    bak_pattern = re.compile(r"loxilb_id_mappings\.json\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    bak_files = [f for f in tmp_path.iterdir() if bak_pattern.search(f.name)]
    assert len(bak_files) == 1  # exactly one from the first run


# ---------------------------------------------------------------------------
# T-02-06: test_corrupt_quarantine_abort
# ---------------------------------------------------------------------------


def test_corrupt_quarantine_abort(upgraded_engine, tmp_path):
    """Corrupt JSON is quarantined, MigrationError raised, no rows inserted (T-02-06).

    Verifies:
    (a) MigrationError is raised.
    (b) A quarantine copy exists at *.corrupt-<UTC-ISO-ts>.json.bak.
    (c) The original source file is NOT renamed to .migrated-* (only copy is taken).
    (d) Zero rows were inserted into loxilb_resource_mapping.
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_bytes(b"{this is not json")

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$")
    corrupt_files = [f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # Quarantine copy contains the original junk bytes
    assert corrupt_files[0].read_bytes() == b"{this is not json"

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


# ---------------------------------------------------------------------------
# CR-04 / Gap C: non-dict top-level JSON must be quarantined, not crash
# ---------------------------------------------------------------------------
#
# Regression tests for the CR-04 DoS vector: a legacy JSON file whose top-level
# value is valid JSON but NOT a dict (e.g. `[]`, `null`, `42`) used to crash the
# controller-worker with `AttributeError: 'list' object has no attribute 'items'`
# because `data.items()` was called immediately after `json.load()` with no type
# check. `AttributeError` is NOT caught by `except (json.JSONDecodeError,
# ValueError)`, so the file was NOT quarantined and `MigrationError` was NOT
# raised.
#
# Each test below asserts the four conditions required by D-47:
#   (a) MigrationError is raised
#   (b) A .corrupt-*.json.bak quarantine copy exists in tmp_path
#   (c) The source file is NOT renamed to .migrated-* (only copied)
#   (d) Zero rows are inserted into loxilb_resource_mapping


def test_non_dict_json_quarantined_list(upgraded_engine, tmp_path):
    """A legacy JSON file with `[]` top-level value is quarantined (CR-04, Gap C)."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps([]))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised (NOT AttributeError)
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$")
    corrupt_files = [f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


def test_non_dict_json_quarantined_null(upgraded_engine, tmp_path):
    """A legacy JSON file with `null` top-level value is quarantined (CR-04, Gap C)."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(None))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised (NOT AttributeError)
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$")
    corrupt_files = [f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


def test_non_dict_json_quarantined_integer(upgraded_engine, tmp_path):
    """A legacy JSON file with `42` top-level value is quarantined (CR-04, Gap C)."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(42))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised (NOT AttributeError)
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$")
    corrupt_files = [f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


# ---------------------------------------------------------------------------
# WR-NEW-02 (02-VERIFICATION Anti-Patterns): the existing CR-04 pre-pass only
# validated dict shape; non-string loxilb_id / resource_type / non-dict
# metadata still reached the DB. The tightened pre-pass rejects each case via
# MigrationError + quarantine — same four assertions as test_corrupt_quarantine_abort.
# ---------------------------------------------------------------------------


def test_non_string_loxilb_id_quarantined(upgraded_engine, tmp_path):
    """WR-NEW-02: a legacy JSON entry whose ``loxilb_id`` is not a string is quarantined."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(
        json.dumps(
            {
                "lb-001": {
                    "loxilb_id": 42,
                    "resource_type": "loadbalancer",
                    "metadata": {},
                }
            }
        )
    )

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(
        r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$"
    )
    corrupt_files = [
        f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)
    ]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


def test_empty_string_loxilb_id_quarantined(upgraded_engine, tmp_path):
    """WR-NEW-02: a legacy JSON entry whose ``loxilb_id`` is an empty string is quarantined."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(
        json.dumps(
            {
                "lb-001": {
                    "loxilb_id": "",
                    "resource_type": "loadbalancer",
                    "metadata": {},
                }
            }
        )
    )

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(
        r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$"
    )
    corrupt_files = [
        f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)
    ]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


def test_none_resource_type_quarantined(upgraded_engine, tmp_path):
    """WR-NEW-02: a legacy JSON entry whose ``resource_type`` is null is quarantined."""
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(
        json.dumps(
            {
                "lb-001": {
                    "loxilb_id": "10.0.0.1:80/tcp-lb-001",
                    "resource_type": None,
                    "metadata": {},
                }
            }
        )
    )

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(
        r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$"
    )
    corrupt_files = [
        f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)
    ]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


# ---------------------------------------------------------------------------
# WR-HOLDOVER-01 (02-VERIFICATION Anti-Patterns): the previous per-row commit
# loop left partial migrations on mid-loop failure. The new bulk API rolls
# back the entire batch and the migrator MUST NOT rename the source on
# failure so a rerun starts clean.
# ---------------------------------------------------------------------------


def test_mid_loop_failure_rolls_back_entire_batch(
    upgraded_engine, tmp_path, monkeypatch
):
    """WR-HOLDOVER-01: a mid-batch failure leaves zero rows and source unrenamed.

    Build a valid 10-record JSON, monkeypatch the store's
    ``insert_legacy_mappings_atomic`` to raise mid-execution. Assert:
      (a) MigrationError is raised.
      (b) Source file NOT renamed (still at original path).
      (c) Zero rows in loxilb_resource_mapping.
      (d) A rerun finds the source still in place (no .migrated-* file).
    """
    # Build a valid 10-record JSON
    big_data = {
        f"atomic-mig-{i}": {
            "loxilb_id": f"10.0.0.1:{i + 5000}/tcp-atomic-mig-{i}",
            "resource_type": "loadbalancer",
            "metadata": {
                "external_ip": "10.0.0.1",
                "port": i + 5000,
                "protocol": "tcp",
                "project_id": "proj-bulk",
            },
        }
        for i in range(10)
    }

    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(json.dumps(big_data))

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # Patch the bulk method to raise mid-execution (simulating a DB constraint
    # violation after add_all but during commit).
    import sqlalchemy.exc

    received_count = {"n": 0}

    def _failing_atomic(records):
        received_count["n"] = len(records)
        raise sqlalchemy.exc.IntegrityError(
            "simulated mid-batch failure", params=None, orig=Exception()
        )

    monkeypatch.setattr(store, "insert_legacy_mappings_atomic", _failing_atomic)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # The migrator MUST pass all 10 records in a single call (not per-row).
    assert received_count["n"] == 10, (
        f"Expected the migrator to call insert_legacy_mappings_atomic with all "
        f"10 records in a single batch; got call with {received_count['n']!r} records."
    )

    # (b) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (c) Zero rows in loxilb_resource_mapping (the patched method raised
    # before any rows were committed; even if the underlying call had been
    # the real bulk method, the all-or-nothing rollback would still leave
    # zero rows).
    assert _row_count(upgraded_engine) == 0

    # (d) A rerun finds the source still in place (no .migrated-* file).
    # Replace the patch with a counter to confirm the rerun re-invokes the
    # bulk method (i.e. the source was NOT consumed).
    rerun_calls = {"n": 0}

    def _count_calls(records):
        rerun_calls["n"] += 1
        raise sqlalchemy.exc.IntegrityError(
            "simulated mid-batch failure (rerun)", params=None, orig=Exception()
        )

    monkeypatch.setattr(store, "insert_legacy_mappings_atomic", _count_calls)
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)
    assert rerun_calls["n"] == 1, (
        f"Rerun should have re-invoked the bulk method exactly once; got "
        f"{rerun_calls['n']!r} calls. If 0, the source was wrongly renamed "
        f"on the first failure."
    )


def test_non_dict_metadata_quarantined(upgraded_engine, tmp_path):
    """WR-NEW-02: a legacy JSON entry whose ``metadata`` is a list is quarantined.

    Without the metadata-type guard, a non-dict metadata reaches the
    migration loop and crashes ``meta.get(...)`` with AttributeError — not
    caught by the (JSONDecodeError, ValueError) handler, so the file would
    not be quarantined and the controller-worker would crash.
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(
        json.dumps(
            {
                "lb-001": {
                    "loxilb_id": "10.0.0.1:80/tcp-lb-001",
                    "resource_type": "loadbalancer",
                    "metadata": ["this", "is", "wrong"],
                }
            }
        )
    )

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised
    with pytest.raises(MigrationError):
        migrate_legacy_json_if_present(store)

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(
        r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$"
    )
    corrupt_files = [
        f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)
    ]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted
    assert _row_count(upgraded_engine) == 0


# ---------------------------------------------------------------------------
# CR-W5-02 (02-VERIFICATION.md gaps[]): the migrator record-builder used to
# bracket-access entry["loxilb_id"] / entry["resource_type"] AFTER the
# pre-pass, creating a fragile implicit contract. Plan 02-12 Task 1 merged
# the pre-pass and record-build into a single walk so bracket access only
# follows isinstance+required_key validation in the same iteration. This
# test injects a hypothetical future sentinel (`_version`) that is NOT in
# the current skip list — and asserts that the merged walk catches the
# sentinel as a malformed entry and routes through the quarantine handler.
# ---------------------------------------------------------------------------


def test_future_sentinel_still_quarantined(
    upgraded_engine, tmp_path
):
    """CR-W5-02: a hypothetical future sentinel slipping past the pre-pass is quarantined.

    Scenario (REVIEW.md CR-02 + VERIFICATION human_verification scenario 2):
    Imagine a future contributor adds a new top-level sentinel key
    ``_version: "1.0"`` to the legacy JSON file format BUT forgets to add
    ``_version`` to the migrator's sentinel skip list. Under the old
    duplicate-walk design, the pre-pass would treat ``_version`` as a real
    entry and raise ValueError (caught), AND the later record-build
    comprehension would also have to mirror the same skip — a fragile
    implicit contract between two distant code blocks.

    Under the merged single walk (Plan 02-12 Task 1, Option A), the
    ``_version`` entry IS treated as a real entry by the only walk, but
    because its value ``"1.0"`` is a string (not a dict), the
    ``isinstance(entry, dict)`` guard raises ValueError — caught by the
    existing ``(json.JSONDecodeError, ValueError)`` handler — which
    quarantines the file and raises MigrationError. The bracket access
    inside ``validated.append(...)`` is never reached for the sentinel.

    Contract test: this asserts the CURRENT behavior. If a future PR adds
    ``_version`` (or another sentinel) to the skip list inside the merged
    walk, this test should be updated to reflect the new sentinel
    behavior — but the assertion that ALL non-skip entries route through
    validation + quarantine MUST be preserved.

    Asserts the SAME four conditions as test_non_string_loxilb_id_quarantined:
      (a) MigrationError is raised, with ``_version`` in the message.
      (b) A .corrupt-*.json.bak file exists in tmp_path.
      (c) Source file is NOT renamed to .migrated-* (only copied).
      (d) Zero rows inserted into loxilb_resource_mapping.
    """
    source = tmp_path / "loxilb_id_mappings.json"
    source.write_text(
        json.dumps(
            {
                # Existing sentinel — already skipped by the merged walk.
                "_storage_path": "/var/lib/octavia/loxilb_id_mappings.json",
                # HYPOTHETICAL future sentinel that is NOT in the current
                # skip guard. Its value is a string (not a dict) so the
                # ``isinstance(entry, dict)`` guard inside the merged walk
                # raises ValueError ("entry for _version is not a dict:
                # '1.0'") — caught by the (JSONDecodeError, ValueError)
                # handler that quarantines the file.
                "_version": "1.0",
                # Real, valid entry that would have migrated successfully
                # if it were the ONLY non-sentinel entry. Including it
                # proves the merged walk fails-fast: even with one valid
                # record present, the malformed sentinel causes ALL
                # records to be quarantined (no partial migration).
                "real-octavia-id-1": {
                    "loxilb_id": "10.0.0.1:80/tcp-real-1",
                    "resource_type": "loadbalancer",
                    "metadata": {
                        "external_ip": "10.0.0.1",
                        "port": 80,
                        "protocol": "tcp",
                        "project_id": "proj-x",
                    },
                },
            }
        )
    )

    CONF.set_override("migrate_legacy_mappings", True, group="loxilb")
    CONF.set_override(
        "id_mapping_storage_path", str(source), group="loxilb"
    )

    store = _make_store(upgraded_engine)

    # (a) MigrationError is raised. The exception message must mention
    # ``_version`` (the offending entry id) so the operator can identify
    # the malformed record in the quarantined .bak file.
    with pytest.raises(MigrationError) as exc_info:
        migrate_legacy_json_if_present(store)
    assert "_version" in str(exc_info.value), (
        f"MigrationError message must cite the offending sentinel "
        f"'_version'; got: {exc_info.value}"
    )

    # (b) A .corrupt-*.json.bak file exists in tmp_path
    corrupt_pattern = re.compile(
        r"loxilb_id_mappings\.json\.corrupt-\d{8}T\d{6}Z\.json\.bak$"
    )
    corrupt_files = [
        f for f in tmp_path.iterdir() if corrupt_pattern.search(f.name)
    ]
    assert len(corrupt_files) == 1, (
        f"Expected exactly 1 .corrupt-*.json.bak file, found: {list(tmp_path.iterdir())}"
    )

    # (c) Source file still at its original path — NOT renamed to .migrated-*
    assert source.exists()
    migrated_pattern = re.compile(r"\.migrated-\d{8}T\d{6}Z\.json\.bak$")
    migrated_files = [
        f for f in tmp_path.iterdir() if migrated_pattern.search(f.name)
    ]
    assert len(migrated_files) == 0, (
        f"Source should NOT have been renamed to .migrated-*; found: {migrated_files}"
    )

    # (d) Zero rows inserted — proves that even though one valid record
    # ('real-octavia-id-1') was present, the all-or-nothing quarantine
    # discarded the entire batch.
    assert _row_count(upgraded_engine) == 0
