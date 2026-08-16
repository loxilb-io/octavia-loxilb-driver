# tests/unit/db/test_assert_schema_at_head.py
"""Tests for assert_schema_at_head: hard-fail on stale/empty schema (T-02-04).

test_raises_on_empty_db — fresh SQLite without running upgrade head must raise
    MigrationRequiredError whose message contains the operator hint.
test_passes_after_upgrade — upgraded SQLite must return None without raising.
"""

import pytest

from octavia_loxilb_driver.db.check import assert_schema_at_head
from octavia_loxilb_driver.db.exceptions import MigrationRequiredError


def test_raises_on_empty_db(sqlite_engine):
    """assert_schema_at_head raises MigrationRequiredError on a fresh DB.

    The error message must contain the operator run-command so that systemd
    journal entries guide the operator without reading the docs.
    """
    with pytest.raises(MigrationRequiredError) as exc_info:
        assert_schema_at_head(sqlite_engine)

    msg = str(exc_info.value)
    assert "octavia-loxilb-db-manage upgrade head" in msg, (
        f"MigrationRequiredError message does not contain the operator hint: {msg!r}"
    )


def test_passes_after_upgrade(upgraded_engine):
    """assert_schema_at_head returns None (no exception) on an upgraded DB."""
    result = assert_schema_at_head(upgraded_engine)
    assert result is None
