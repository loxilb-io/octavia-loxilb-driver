# tests/unit/db/test_migrations.py
"""Tests for the Alembic migration that creates loxilb_resource_mapping tables.

Verifies MAP-01 (tables exist after upgrade) and RESEARCH Pitfall 3 (custom
version_table loxilb_alembic_version is used instead of the default alembic_version).
"""

import os

import sqlalchemy

# Absolute path to the migrations directory (mirrors conftest._MIGRATIONS_DIR) —
# used to build a ScriptDirectory for the append-only chain assertion below.
_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "octavia_loxilb_driver",
    "db",
    "migrations",
)


def test_upgrade_creates_tables(upgraded_engine):
    """Both loxilb tables must exist after running 'alembic upgrade head'."""
    inspector = sqlalchemy.inspect(upgraded_engine)
    tables = inspector.get_table_names()
    assert "loxilb_resource_mapping" in tables, (
        "loxilb_resource_mapping table not found after upgrade"
    )
    assert "loxilb_member_mapping" in tables, (
        "loxilb_member_mapping table not found after upgrade"
    )


def test_uses_loxilb_alembic_version_table(upgraded_engine):
    """The migration must use 'loxilb_alembic_version', not 'alembic_version'.

    Protects against RESEARCH Pitfall 3 regression: if version_table is omitted
    from env.py, Alembic writes to Octavia core's 'alembic_version' table and
    corrupts Octavia's own migration tracking.
    """
    inspector = sqlalchemy.inspect(upgraded_engine)
    tables = inspector.get_table_names()
    assert "loxilb_alembic_version" in tables, (
        "loxilb_alembic_version version table not found — Alembic used the wrong "
        "version_table (default 'alembic_version'). Check env.py."
    )
    assert "alembic_version" not in tables, (
        "Default 'alembic_version' table found — migration is writing to Octavia's "
        "version table instead of the driver-specific one."
    )


def test_loxilb_lb_lock_table_exists_after_upgrade(upgraded_engine):
    """CR-NEW-02 regression guard: loxilb_lb_lock must exist at alembic head.

    Plan 02-06 originally added the loxilb_lb_lock DDL by editing the body of
    the already-published 0001 revision, which silently broke operators on
    pre-wave-4 0001 (their schema didn't get the table even though the
    revision id was unchanged). Plan 02-09 split the DDL into its own
    append-only revision 0002. This test asserts that the upgrade chain
    0001 -> 0002 still ends with loxilb_lb_lock created, so any future
    commit that removes the lock-table DDL from 0002 without re-adding it
    elsewhere will fail this test in CI.
    """
    inspector = sqlalchemy.inspect(upgraded_engine)
    tables = inspector.get_table_names()
    assert "loxilb_lb_lock" in tables, (
        "loxilb_lb_lock table not found after upgrade — CR-NEW-02 regression: "
        "did revision 0002 fail to apply, or was loxilb_lb_lock removed from "
        "0001 without 0002 being added?"
    )


def test_revision_0003_present_in_chain(upgraded_engine):
    """WR-NEW-03 regression guard: 0003 stays in the chain; head is now 0004.

    Plan 02-10 (Anti-Patterns WR-NEW-03) added revision 0003 to formalize
    the loxilb_lb_lock cleanup mechanism. The mechanism is application-level
    cleanup in ``delete_resource_mapping`` (not a CASCADE FK — see the
    revision-0003 module docstring + 02-10-SUMMARY.md for the architectural
    rationale: ``loxilb_resource_mapping.service_name`` is not unique, so a
    single-column FK target is incompatible with the multi-row data model).
    The revision itself is a no-op marker that advances the chain.

    Bug #51 (14.2) later appended revision 0004
    (``0004_member_mapping_has_health_monitor``, down_revision="0003"), so the
    real alembic head is now "0004". This test therefore asserts the CURRENT
    head (0004) AND, independently, that 0003 remains reachable in the chain —
    matching the test's name (``0003_present_in_chain``). Anchoring the
    in-chain check to a ScriptDirectory walk (rather than the exact head)
    means a future append-only revision 0005 won't re-break it.

    IN-W5-02 (REVIEW.md IN-02): switched from a raw SELECT against the
    ``loxilb_alembic_version`` table to
    ``MigrationContext.configure(conn, opts).get_current_revision()`` so
    the test no longer couples to alembic's version-table schema.
    """
    from alembic.config import Config as AlembicConfig
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    with upgraded_engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={"version_table": "loxilb_alembic_version"},
        )
        current = ctx.get_current_revision()
        assert current == "0004", (
            f"Expected alembic head to be '0004', got {current!r}. "
            "Did a revision fail to apply, or was the head revision removed?"
        )

    # WR-NEW-03 append-only guard: 0003 must remain reachable in the chain
    # (its removal would break the loxilb_lb_lock cleanup formalization).
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", os.path.normpath(_MIGRATIONS_DIR))
    script = ScriptDirectory.from_config(cfg)
    chain_revisions = {rev.revision for rev in script.walk_revisions()}
    assert "0003" in chain_revisions, (
        f"Revision '0003' missing from the alembic chain {sorted(chain_revisions)!r}; "
        "it must remain present (append-only history)."
    )
