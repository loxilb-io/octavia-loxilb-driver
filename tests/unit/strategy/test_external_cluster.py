# tests/unit/strategy/test_external_cluster.py
"""Goalposts for ``octavia_loxilb_driver.strategy.external_cluster`` (D-56).

RED until Plan 03-04 lands ``strategy/external_cluster.py``. The
``ExternalClusterStrategy`` is the v1-functional strategy — talks to an
operator-managed LoxiLB cluster, instantiates the 5 sub-drivers, and exposes
no-op ``bootstrap``/``teardown`` because the cluster pre-exists.
"""

from __future__ import annotations

from unittest import mock


def test_external_cluster_strategy_imports() -> None:
    """RED until Plan 03-04: ``strategy.external_cluster`` must be importable."""
    from octavia_loxilb_driver.strategy.external_cluster import (
        ExternalClusterStrategy,  # noqa: F401
    )


def test_external_cluster_strategy_subclasses_backend_strategy() -> None:
    from octavia_loxilb_driver.strategy.base import BackendStrategy
    from octavia_loxilb_driver.strategy.external_cluster import ExternalClusterStrategy

    assert issubclass(ExternalClusterStrategy, BackendStrategy)


def _make_strategy():
    """Instantiate ExternalClusterStrategy with mocked sub-driver deps.

    Strategy ctor expects (api_client, resource_mapper, config) — all three are
    replaced with MagicMock so we can exercise the SubDrivers wiring without
    touching LoxiLB or oslo.config.
    """
    from octavia_loxilb_driver.strategy.external_cluster import ExternalClusterStrategy

    return ExternalClusterStrategy(
        api_client=mock.MagicMock(),
        resource_mapper=mock.MagicMock(),
        config=mock.MagicMock(),
    )


def test_external_cluster_get_sub_drivers_returns_5_sub_driver_instances() -> None:
    from octavia_loxilb_driver.strategy.base import SubDrivers

    strategy = _make_strategy()
    sd = strategy.get_sub_drivers()

    assert isinstance(sd, SubDrivers), (
        f"get_sub_drivers() must return a SubDrivers NamedTuple; got {type(sd)}"
    )
    # Each field must be a non-None instance (the actual sub-driver class).
    for field in ("lb", "listener", "pool", "member", "healthmonitor"):
        assert getattr(sd, field) is not None, (
            f"SubDrivers.{field} must be a sub-driver instance; got None"
        )


def test_external_cluster_bootstrap_is_no_op() -> None:
    """``bootstrap(intent)`` must return None without raising (cluster pre-exists)."""
    strategy = _make_strategy()
    # Use a plain object — ExternalClusterStrategy.bootstrap shouldn't introspect
    # beyond logging an intent.id attribute, and even that is debug-only.
    intent = mock.MagicMock()
    intent.id = "lb-001"
    result = strategy.bootstrap(intent)
    assert result is None


def test_external_cluster_teardown_is_no_op_with_cascade_true() -> None:
    strategy = _make_strategy()
    intent = mock.MagicMock()
    intent.id = "lb-001"
    result = strategy.teardown(intent, cascade=True)
    assert result is None
