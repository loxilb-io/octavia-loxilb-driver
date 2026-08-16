# tests/conftest.py

"""Shared pytest fixtures and Hypothesis profile registration.

Phase 2 contribution
--------------------
Registers the ``unit`` (max_examples=200) and ``nightly`` (max_examples=2000)
Hypothesis profiles and loads ``unit`` by default. The CLI overrides via
``pytest --hypothesis-profile=nightly``.

This is the only place that may call ``hypothesis.settings.load_profile()`` —
test modules MUST NOT call ``load_profile`` (RESEARCH Pitfall 4). Calling
``load_profile`` from a test module's ``setup_module`` would silently switch
unit-CI to the nightly profile and balloon test runtime.

Phase 3 / Plan 01 contribution
------------------------------
Adds the ``_make_driver_with_mocked_deps`` factory and ``_make_sentinel_for``
helper consumed by ``tests/unit/contract/test_contract_compliance.py``. The
factory patches LoxiLBAPIClient.__init__, oslo_messaging.get_rpc_client, and
ResourceMapper / config side-effects so ``LoxiLBProviderDriver()`` can
instantiate cheaply for parametric contract assertions without an actual LoxiLB
endpoint, OpenStack DB, or RPC transport.

Phase 3 / Plan 05 amendment
----------------------------
Added sys.modules stubs for ``octavia.*`` and ``octavia_lib.*`` submodules that
are not installed in the local dev environment. These stubs allow
``LoxiLBProviderDriver`` to be imported and instantiated in unit tests without
a full OpenStack control-plane install (env-note: local dev is missing octavia
server, openstacksdk/octavia server-side modules).
"""

import sys
from typing import Any
from unittest import mock

from hypothesis import HealthCheck, settings

# ---------------------------------------------------------------------------
# Octavia server-side stub modules (not installed in local dev env).
# These are injected into sys.modules BEFORE any driver module is imported so
# that module-level imports like ``from octavia.common import constants`` or
# ``from octavia.common import rpc`` succeed without the full OpenStack
# control-plane being present.
#
# The stubs expose only the attributes actually referenced at module-load time
# (not behind a runtime call). Runtime behaviour is further patched in
# _make_driver_with_mocked_deps.
# ---------------------------------------------------------------------------

def _make_octavia_stub():
    """Build a minimal mock tree for the ``octavia`` server package."""
    octavia = mock.MagicMock(name="octavia")
    # octavia.common.constants values referenced at module-load time
    octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT = "loxilb_controller_agent"
    # octavia.common.rpc must have a callable get_client
    octavia.common.rpc.get_client = mock.MagicMock(return_value=mock.MagicMock())
    return octavia


def _ensure_octavia_stubs():
    """Insert ``octavia.*`` module stubs into sys.modules if not already present."""
    if "octavia" not in sys.modules:
        _octavia = _make_octavia_stub()
        # Register top-level and key sub-packages so ``from octavia.X import Y`` works.
        sys.modules["octavia"] = _octavia
        sys.modules["octavia.common"] = _octavia.common
        sys.modules["octavia.common.constants"] = _octavia.common.constants
        sys.modules["octavia.common.rpc"] = _octavia.common.rpc
        sys.modules["octavia.db"] = _octavia.db
        sys.modules["octavia.db.repositories"] = _octavia.db.repositories
        sys.modules["octavia.common.base_taskflow"] = _octavia.common.base_taskflow
        sys.modules["octavia.controller"] = _octavia.controller
        sys.modules["octavia.controller.worker"] = _octavia.controller.worker
        sys.modules["octavia.controller.worker.v2"] = _octavia.controller.worker.v2
        sys.modules["octavia.controller.worker.v2.flows"] = (
            _octavia.controller.worker.v2.flows
        )
        sys.modules["octavia.common.service"] = _octavia.common.service


# Apply stubs at import time so any conftest-level imports see them.
_ensure_octavia_stubs()


settings.register_profile(
    "unit",
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "nightly",
    max_examples=2000,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("unit")


# ---------------------------------------------------------------------------
# Phase 3 / Plan 01 — Contract-test scaffolding helpers (D-70/D-71/D-72).
# ---------------------------------------------------------------------------

# Sentinel payloads keyed by ABC method name. Shape matches what the live
# octavia-api passes — minimal dict (id + project_id) sufficient for the contract
# tests, which exercise method dispatch and raise-shape, not real provisioning.
_SENTINEL_LB = {"loadbalancer_id": "lb-001", "project_id": "p1"}
_SENTINEL_LISTENER = {"listener_id": "ls-001", "project_id": "p1"}
_SENTINEL_POOL = {"pool_id": "pl-001", "project_id": "p1"}
_SENTINEL_MEMBER = {"member_id": "m-001", "pool_id": "pl-001", "project_id": "p1"}
_SENTINEL_HM = {"healthmonitor_id": "hm-001", "pool_id": "pl-001", "project_id": "p1"}
_SENTINEL_L7P = {"l7policy_id": "l7p-001", "project_id": "p1"}
_SENTINEL_L7R = {"l7rule_id": "l7r-001", "l7policy_id": "l7p-001", "project_id": "p1"}


def _make_sentinel_for(method_name: str) -> Any:
    """Return a minimal sentinel payload appropriate for the given ABC method.

    The returned value is whatever Octavia would normally hand the driver —
    a dict for most CRUD entry points, a string ID for ``loadbalancer_failover``,
    or a 2-tuple for ``*_update`` methods.
    """
    if method_name == "loadbalancer_failover":
        return "lb-001"
    if method_name == "create_vip_port":
        return ("lb-001", "p1", {"port_id": "port-001"}, [])
    if method_name == "member_batch_update":
        return ("pl-001", [_SENTINEL_MEMBER])
    if method_name in ("validate_flavor", "validate_availability_zone"):
        return {"unsupported_key": "x"}
    if method_name in (
        "get_supported_flavor_metadata",
        "get_supported_availability_zone_metadata",
    ):
        return None
    base, _, suffix = method_name.rpartition("_")
    if base == "loadbalancer":
        payload = _SENTINEL_LB
    elif base == "listener":
        payload = _SENTINEL_LISTENER
    elif base == "pool":
        payload = _SENTINEL_POOL
    elif base == "member":
        payload = _SENTINEL_MEMBER
    elif base == "health_monitor":
        payload = _SENTINEL_HM
    elif base == "l7policy":
        payload = _SENTINEL_L7P
    elif base == "l7rule":
        payload = _SENTINEL_L7R
    else:
        payload = {"id": "x-001", "project_id": "p1"}
    if suffix == "update":
        return (payload, payload)
    return payload


def _make_driver_with_mocked_deps():
    """Instantiate ``LoxiLBProviderDriver`` with all expensive deps mocked.

    Patches:
      * ``octavia_loxilb_driver.api.loxilb_client.LoxiLBAPIClient.__init__`` —
        avoid contacting any LoxiLB endpoint.
      * ``oslo_messaging.get_rpc_client`` — return a Mock so no RPC transport
        is wired up.
      * ``oslo_messaging.get_transport`` — return a Mock.
      * ``octavia_loxilb_driver.common.config.validate_config`` — avoid raising
        on missing endpoint config (test config has no api_endpoints set).
      * ``octavia_loxilb_driver.common.config.setup_logging`` — no-op so the test
        process logging config is untouched.
    Note: ResourceMapper patch removed in Plan 03-06 D-60 Stage C — provider_driver
    no longer imports ResourceMapper; resource_mapper is set to None directly.
    The patches are applied as a stack of mock.patch context managers; the
    factory returns the instantiated driver. Callers MUST keep a reference to
    the driver — the patches are torn down at function exit (mock.patch context
    managers exit when the with-block ends), which here is the end of this
    function, but the patches were only needed during ``__init__``; the
    resulting driver retains the Mock attributes safely.
    """
    # Ensure octavia stubs are present (idempotent).
    _ensure_octavia_stubs()

    # Patches active only during __init__ — the resulting driver object retains
    # its bound Mock attributes (api_client, resource_mapper, client) after the
    # context exits, so subsequent method calls still work.
    patches = [
        mock.patch(
            "octavia_loxilb_driver.api.loxilb_client.LoxiLBAPIClient.__init__",
            return_value=None,
        ),
        # D-60 Stage C: ResourceMapper facade deleted from resource_mapping.mapper.
        # provider_driver.py no longer imports ResourceMapper; patch removed.
        mock.patch(
            "oslo_messaging.get_rpc_client", return_value=mock.MagicMock()
        ),
        mock.patch(
            "oslo_messaging.get_transport", return_value=mock.MagicMock()
        ),
        mock.patch(
            "octavia_loxilb_driver.common.config.validate_config", return_value=[]
        ),
        mock.patch(
            "octavia_loxilb_driver.common.config.setup_logging", return_value=None
        ),
    ]
    for p in patches:
        p.start()
    try:
        from octavia_loxilb_driver.driver.provider_driver import LoxiLBProviderDriver

        driver = LoxiLBProviderDriver()
    finally:
        for p in patches:
            p.stop()
    return driver
