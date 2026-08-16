# tests/unit/contract/test_contract_compliance.py
"""TestContractCompliance — parametric goalposts (D-71).

Iterates over all 28 octavia-lib ProviderDriver ABC methods (CONTRACT-01) and
asserts:
  (a) ``LoxiLBProviderDriver`` declares each method (``hasattr``).
  (b) The implementation signature matches the ABC signature (catches the
      CONTRACT-06 ``member_batch_update(pool_id, members)`` regression and the
      RUNTIME-11 / CONTRACT-07 flavor/AZ/failover regressions).
  (c) For L7 methods (CONTRACT-02 — l7policy_*, l7rule_*), the implementation
      MUST raise ``octavia_lib.api.drivers.exceptions.UnsupportedOptionError``
      synchronously when called. Today (start of Phase 3) the L7 methods do NOT
      raise — these parametrized cases are RED and turn GREEN when Plan 03-05
      lands CONTRACT-02.

Per RESEARCH A-2 the 28-method table covers all ABC methods (including
``create_vip_port``, ``loadbalancer_failover``, ``get_supported_flavor_metadata``,
``validate_flavor``, ``get_supported_availability_zone_metadata``,
``validate_availability_zone``) — NOT just the 22 headline CRUD methods.
"""

from __future__ import annotations

import inspect

import pytest
from octavia_lib.api.drivers import exceptions as driver_exceptions
from octavia_lib.api.drivers import provider_base

from tests.conftest import _make_driver_with_mocked_deps, _make_sentinel_for

# Source of truth — (method_name, expected_args, raises_cls_or_None).
# expected_args is the ordered parameter list of the ABC method (excluding self);
# expected to match the implementation signature exactly.
# raises_cls=UnsupportedOptionError for the 6 L7 methods (CONTRACT-02).
_UO = driver_exceptions.UnsupportedOptionError

CONTRACT_METHODS: list[tuple[str, list[str], type | None]] = [
    # Load Balancer (5)
    ("create_vip_port",
     ["self", "loadbalancer_id", "project_id", "vip_dictionary", "additional_vip_dicts"],
     None),
    ("loadbalancer_create", ["self", "loadbalancer"], None),
    ("loadbalancer_delete", ["self", "loadbalancer", "cascade"], None),
    ("loadbalancer_failover", ["self", "loadbalancer_id"], None),
    ("loadbalancer_update", ["self", "old_loadbalancer", "new_loadbalancer"], None),
    # Listener (3)
    ("listener_create", ["self", "listener"], None),
    ("listener_delete", ["self", "listener"], None),
    ("listener_update", ["self", "old_listener", "new_listener"], None),
    # Pool (3)
    ("pool_create", ["self", "pool"], None),
    ("pool_delete", ["self", "pool"], None),
    ("pool_update", ["self", "old_pool", "new_pool"], None),
    # Member (4)
    ("member_create", ["self", "member"], None),
    ("member_delete", ["self", "member"], None),
    ("member_update", ["self", "old_member", "new_member"], None),
    ("member_batch_update", ["self", "pool_id", "members"], None),  # CONTRACT-06
    # Health Monitor (3)
    ("health_monitor_create", ["self", "healthmonitor"], None),
    ("health_monitor_delete", ["self", "healthmonitor"], None),
    ("health_monitor_update", ["self", "old_healthmonitor", "new_healthmonitor"], None),
    # L7 Policy (3) - CONTRACT-02 RED until Plan 03-05
    ("l7policy_create", ["self", "l7policy"], _UO),
    ("l7policy_delete", ["self", "l7policy"], _UO),
    ("l7policy_update", ["self", "old_l7policy", "new_l7policy"], _UO),
    # L7 Rule (3) - CONTRACT-02 RED until Plan 03-05
    ("l7rule_create", ["self", "l7rule"], _UO),
    ("l7rule_delete", ["self", "l7rule"], _UO),
    ("l7rule_update", ["self", "old_l7rule", "new_l7rule"], _UO),
    # Flavor (2) - CONTRACT-11 / RUNTIME-11
    ("get_supported_flavor_metadata", ["self"], None),
    ("validate_flavor", ["self", "flavor_metadata"], None),
    # Availability Zone (2) - CONTRACT-11
    ("get_supported_availability_zone_metadata", ["self"], None),
    ("validate_availability_zone", ["self", "availability_zone_metadata"], None),
]

assert len(CONTRACT_METHODS) == 28, (
    f"Phase 3 RESEARCH A-2 requires all 28 ABC methods; got {len(CONTRACT_METHODS)}"
)


@pytest.mark.parametrize(
    "method_name,expected_args,raises_cls",
    CONTRACT_METHODS,
    ids=[m[0] for m in CONTRACT_METHODS],
)
def test_contract(
    method_name: str,
    expected_args: list[str],
    raises_cls: type | None,
) -> None:
    # (a) Driver must declare the method.
    from octavia_loxilb_driver.driver.provider_driver import LoxiLBProviderDriver

    assert hasattr(LoxiLBProviderDriver, method_name), (
        f"LoxiLBProviderDriver missing required ABC method '{method_name}'"
    )

    # (b) Signature compatibility - implementation params must include ABC params
    # in order. Extra default-valued params (e.g. metadata context dicts the driver
    # threads through internally) are tolerated; missing or reordered params fail.
    abc_sig = inspect.signature(getattr(provider_base.ProviderDriver, method_name))
    impl_sig = inspect.signature(getattr(LoxiLBProviderDriver, method_name))
    abc_params = list(abc_sig.parameters.keys())
    impl_params = list(impl_sig.parameters.keys())
    assert abc_params == expected_args, (
        f"Test table out of date for {method_name}: ABC has {abc_params}, "
        f"table has {expected_args}"
    )
    # Implementation must declare at least the ABC params in matching order.
    assert impl_params[: len(abc_params)] == abc_params, (
        f"Signature mismatch for {method_name}: ABC={abc_params}, "
        f"impl={impl_params}"
    )

    # (c) L7 methods must raise UnsupportedOptionError (CONTRACT-02). Today this
    # is RED — Plan 03-05 turns it GREEN by adding synchronous raises to the L7
    # method bodies.
    if raises_cls is not None:
        driver = _make_driver_with_mocked_deps()
        sentinel = _make_sentinel_for(method_name)
        with pytest.raises(raises_cls):
            method = getattr(driver, method_name)
            if isinstance(sentinel, tuple):
                method(*sentinel)
            else:
                method(sentinel)


# ---------------------------------------------------------------------------
# Boundary-translation tests (CONTRACT-09) — Plan 03-03 Task 2
# ---------------------------------------------------------------------------

class TestBoundaryTranslation:
    """Verify _translate_loxilb_exceptions decorator (CONTRACT-09).

    The decorator must:
    - Map LoxiLBResourceNotFoundException -> driver_exceptions.NotFound
    - Map LoxiLBResourceConflictException -> driver_exceptions.DriverError
      (octavia-lib>=3.8.0 floor has no Conflict; commit 5c2d0ac2)
    - Map generic LoxiLBDriverException -> driver_exceptions.DriverError
    - Pass through octavia-lib exceptions unchanged (no double-wrap)

    Architecture note (Plan 03-05 amendment): provider_driver.py methods now
    validate intent via Pydantic + gate BEFORE any sub-driver call (D-57/D-62).
    The boundary translation tests inject exceptions via
    ``validate_loxilb_compatible`` (the chokepoint called from every decorated
    CRUD method after Pydantic validation). This avoids relying on sync sub-driver
    calls that no longer exist in the method body.

    Injection point (Plan 14.2-03): the tests drive ``loadbalancer_update``,
    which STILL calls ``validate_loxilb_compatible`` after Pydantic validation.
    The DELETE path deliberately dropped the gate (Bug #44 / GAP-LX-006), so
    driving ``loadbalancer_delete`` no longer reaches the patched chokepoint.
    """

    # Minimal valid LoadBalancer dict that passes Pydantic validation.
    _VALID_LB = {
        "id": "lb-001",
        "project_id": "p1",
        "vip_address": "10.0.0.1",
    }

    def test_boundary_not_found(self):
        """LoxiLBResourceNotFoundException is translated to NotFound at provider boundary."""
        from unittest.mock import patch

        from octavia_loxilb_driver.common.exceptions import (
            LoxiLBResourceNotFoundException,
        )
        from tests.conftest import _make_driver_with_mocked_deps

        driver = _make_driver_with_mocked_deps()

        exc = LoxiLBResourceNotFoundException("loadbalancer", "lb-001")
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.validate_loxilb_compatible",
            side_effect=exc,
        ), pytest.raises(driver_exceptions.NotFound):
            driver.loadbalancer_update(self._VALID_LB, self._VALID_LB)

    def test_boundary_conflict(self):
        """LoxiLBResourceConflictException is translated to DriverError at the provider boundary.

        The decorator DELIBERATELY maps LoxiLBResourceConflictException -> DriverError (NOT
        Conflict) for octavia-lib>=3.8.0 floor compatibility: octavia-lib had no ``Conflict``
        class at the declared floor (commit 5c2d0ac2). The 409 still surfaces in the fault
        strings. Do NOT change the source to raise Conflict — that would AttributeError on the
        3.8.0 floor. (Future improvement, OUT OF SCOPE for 14.2: a
        ``getattr(driver_exceptions, "Conflict", driver_exceptions.DriverError)`` fallback could
        raise Conflict on newer octavia-lib while staying floor-safe — separate source task.)
        """
        from unittest.mock import patch

        from octavia_loxilb_driver.common.exceptions import (
            LoxiLBResourceConflictException,
        )
        from tests.conftest import _make_driver_with_mocked_deps

        driver = _make_driver_with_mocked_deps()

        exc = LoxiLBResourceConflictException("loadbalancer", "lb-001")
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.validate_loxilb_compatible",
            side_effect=exc,
        ), pytest.raises(driver_exceptions.DriverError):
            driver.loadbalancer_update(self._VALID_LB, self._VALID_LB)

    def test_boundary_driver_error_fallback(self):
        """Generic LoxiLBDriverException is translated to DriverError at provider boundary."""
        from unittest.mock import patch

        from octavia_loxilb_driver.common.exceptions import LoxiLBDriverException
        from tests.conftest import _make_driver_with_mocked_deps

        driver = _make_driver_with_mocked_deps()

        exc = LoxiLBDriverException("internal error")
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.validate_loxilb_compatible",
            side_effect=exc,
        ), pytest.raises(driver_exceptions.DriverError):
            driver.loadbalancer_update(self._VALID_LB, self._VALID_LB)

    def test_boundary_passthrough_unsupported_option(self):
        """octavia_lib UnsupportedOptionError raised inside provider is propagated unchanged."""
        from tests.conftest import _make_driver_with_mocked_deps

        driver = _make_driver_with_mocked_deps()

        with pytest.raises(driver_exceptions.UnsupportedOptionError):
            # validate_flavor raises UnsupportedOptionError synchronously — no sub-driver call
            driver.validate_flavor({"unsupported_key": "x"})

    def test_boundary_pydantic_validation_error(self):
        """pydantic.ValidationError raised by model_validate is translated to DriverError at provider boundary (T-03-04a-01)."""
        from unittest.mock import patch

        import pydantic

        from tests.conftest import _make_driver_with_mocked_deps

        driver = _make_driver_with_mocked_deps()

        # Build a real pydantic.ValidationError by asking the LoadBalancer model to
        # validate a dict that is guaranteed to fail (missing required field 'id').
        # This avoids depending on pydantic_core internals while producing a genuine
        # ValidationError instance to use as side_effect.
        from octavia_loxilb_driver.schema.octavia_intent.load_balancer import (
            LoadBalancer,
        )

        try:
            LoadBalancer.model_validate({})
        except pydantic.ValidationError as _ve:
            real_exc = _ve
        else:
            raise AssertionError("Expected pydantic.ValidationError from empty dict")

        with patch(
            "octavia_loxilb_driver.driver.provider_driver.LoadBalancer.model_validate",
            side_effect=real_exc,
        ), pytest.raises(driver_exceptions.DriverError):
            driver.loadbalancer_create(self._VALID_LB)
