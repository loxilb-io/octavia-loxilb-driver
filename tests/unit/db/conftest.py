# tests/unit/db/conftest.py
"""Shared DB-test fixtures: in-memory SQLite engine with PRAGMA foreign_keys=ON
+ Alembic-upgraded schema.

Note: SQLite silently ignores SELECT ... FOR UPDATE at runtime (RESEARCH Pitfall 2).
Tests that need to assert FOR UPDATE behaviour inspect compiled SQL strings rather
than runtime locking (test_for_update_in_sql in test_resource_mapping_store.py).
The PRAGMA foreign_keys=ON event listener IS required for ON DELETE CASCADE to work
on SQLite (RESEARCH DDL Notes).
"""

import os

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event

from octavia_loxilb_driver.db.models import (
    Base,  # noqa: F401 — triggers metadata registration
)

# Absolute path to the migrations directory — needed when tests run from any cwd.
_MIGRATIONS_DIR = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "octavia_loxilb_driver",
    "db",
    "migrations",
)


def _make_engine(db_url: str):
    """Create an SQLite engine with PRAGMA foreign_keys=ON.

    The PRAGMA is required for ON DELETE CASCADE to be enforced on SQLite.
    WITHOUT it, deleting a parent row does NOT cascade to child rows, and
    test_cascade_delete would silently pass even with a broken FK implementation.
    """
    engine = create_engine(db_url)

    @event.listens_for(engine, "connect")
    def _fk_pragma(conn, _record):
        conn.execute("PRAGMA foreign_keys=ON")

    return engine


@pytest.fixture
def sqlite_engine(tmp_path):
    """Return a file-based SQLite engine with PRAGMA foreign_keys=ON enabled.

    Uses a temporary file (not :memory:) so that multiple SQLAlchemy Engine
    objects and Alembic connections created during the same test all see the
    same persistent database — required for assert_schema_at_head to read
    the loxilb_alembic_version table that the upgrade fixture populated.
    """
    db_path = tmp_path / "test_loxilb.db"
    db_url = f"sqlite:///{db_path}"
    return _make_engine(db_url)


@pytest.fixture
def upgraded_engine(sqlite_engine):
    """Return a file-based SQLite engine with the initial migration applied.

    Runs alembic upgrade head against the same file-based DB used by sqlite_engine
    so that ORM sessions and assert_schema_at_head all connect to the same
    populated database.
    """
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", os.path.normpath(_MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", str(sqlite_engine.url))
    # Override version_table so our migration uses loxilb_alembic_version
    cfg.set_main_option("version_table", "loxilb_alembic_version")
    alembic_command.upgrade(cfg, "head")
    return sqlite_engine
