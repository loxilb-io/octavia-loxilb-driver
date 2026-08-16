# tests/unit/strategy/test_base.py
"""Goalposts for ``octavia_loxilb_driver.strategy.base`` (ARCH-01).

Tests the ABC + NamedTuple contract that Plan 03-04 lands. Today these tests
are RED — the ``octavia_loxilb_driver.strategy`` package does not exist —
and the ImportError is the explicit RED signal.

When Plan 03-04 lands ``strategy/base.py`` the imports below resolve and:
  * BackendStrategy must be an ``abc.ABC`` subclass.
  * BackendStrategy must declare abstract methods:
      get_sub_drivers, bootstrap, teardown, heartbeat.
  * failover() must have a concrete default implementation that raises
    ``octavia_lib.api.drivers.exceptions.DriverError`` (CONTRACT-07).
  * SubDrivers must be a ``typing.NamedTuple`` with fields exactly
    ('lb', 'listener', 'pool', 'member', 'healthmonitor').
"""

from __future__ import annotations

import abc
import inspect
import typing


def test_backend_strategy_imports() -> None:
    """RED until Plan 03-04: ``strategy.base`` module must be importable."""
    from octavia_loxilb_driver.strategy.base import (  # noqa: F401
        BackendStrategy,
        SubDrivers,
    )


def test_backend_strategy_is_abc() -> None:
    from octavia_loxilb_driver.strategy.base import BackendStrategy

    assert inspect.isclass(BackendStrategy)
    assert issubclass(BackendStrategy, abc.ABC), (
        f"BackendStrategy must subclass abc.ABC; got bases {BackendStrategy.__bases__}"
    )


def test_backend_strategy_abstract_methods() -> None:
    from octavia_loxilb_driver.strategy.base import BackendStrategy

    expected_abstracts = {"get_sub_drivers", "bootstrap", "teardown", "heartbeat"}
    actual_abstracts = set(BackendStrategy.__abstractmethods__)
    missing = expected_abstracts - actual_abstracts
    assert not missing, (
        f"BackendStrategy must declare abstract methods {expected_abstracts}; "
        f"missing {missing}"
    )


def test_backend_strategy_failover_default_raises_driver_error() -> None:
    """CONTRACT-07: ``failover`` has a concrete default that raises DriverError."""
    from octavia_lib.api.drivers import exceptions as driver_exceptions

    from octavia_loxilb_driver.strategy.base import BackendStrategy

    # failover must NOT be abstract — it has a concrete default body that
    # raises DriverError. Concrete subclasses MAY override (Phase 4 EXT-03).
    assert "failover" not in BackendStrategy.__abstractmethods__, (
        "BackendStrategy.failover must be concrete (default-implementation), "
        "not abstract — CONTRACT-07 requires the default raises DriverError."
    )

    # Build the smallest legal subclass to exercise the default failover().
    class _MinimalStrategy(BackendStrategy):
        def get_sub_drivers(self):
            return None

        def bootstrap(self, intent):
            return None

        def teardown(self, intent, cascade):
            return None

        def heartbeat(self, intent):
            return None

    import pytest

    with pytest.raises(driver_exceptions.DriverError):
        _MinimalStrategy().failover("lb-001")


def test_sub_drivers_namedtuple_shape() -> None:
    from octavia_loxilb_driver.strategy.base import SubDrivers

    # NamedTuple subclasses tuple but expose a `_fields` attribute.
    assert issubclass(SubDrivers, tuple), (
        f"SubDrivers must be a tuple subclass (NamedTuple); got {SubDrivers.__mro__}"
    )
    assert hasattr(SubDrivers, "_fields"), (
        "SubDrivers must expose ``_fields`` (typing.NamedTuple contract)"
    )
    assert SubDrivers._fields == (
        "lb",
        "listener",
        "pool",
        "member",
        "healthmonitor",
    ), (
        f"SubDrivers fields mismatch: expected ('lb','listener','pool','member',"
        f"'healthmonitor'), got {SubDrivers._fields}"
    )
    # Confirm typing.NamedTuple provenance (vs. collections.namedtuple).
    assert getattr(SubDrivers, "__orig_bases__", ()) or hasattr(
        SubDrivers, "__annotations__"
    ), (
        "SubDrivers must be typing.NamedTuple (annotated fields), "
        "not collections.namedtuple"
    )
    # Best-effort additional check: typing.NamedTuple-based classes have a
    # __annotations__ mapping with one entry per field.
    if hasattr(SubDrivers, "__annotations__"):
        assert set(SubDrivers.__annotations__) >= set(SubDrivers._fields), (
            f"SubDrivers annotations {set(SubDrivers.__annotations__)} do not "
            f"cover all fields {set(SubDrivers._fields)}"
        )
    _ = typing  # silence unused-import lint when this branch is taken
