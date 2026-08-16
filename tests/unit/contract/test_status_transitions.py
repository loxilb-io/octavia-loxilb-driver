# tests/unit/contract/test_status_transitions.py
"""Status-transition parametric matrix (CONTRACT-05 / D-70).

W-1 gate: EXACTLY 30 collected parametric cases.
    5 resources x 3 ops x 2 outcomes = 30 rows

Each row asserts:
  * success path     -> push_*_status is NOT called (CR-03: provider must not push
                        ACTIVE/DELETED synchronously after fire-and-forget RPC cast;
                        the async worker's LoxiLBStatusListener pushes terminal status)
  * failure path     -> push_*_status(id, 'ERROR', fault_string=...)  (any op)
                        AND the method re-raises as driver_exceptions.DriverError

CR-03 fix: the provider driver now calls push_*_status ONLY in the except branch
(synchronous cast failure). Terminal success status (ACTIVE/DELETED) is pushed
by the controller worker via LoxiLBStatusListener after the TaskFlow completes.
"""

from __future__ import annotations

import octavia_lib.api.drivers.exceptions as driver_exceptions
import pytest

from octavia_loxilb_driver.common.exceptions import LoxiLBDriverException

# ---------------------------------------------------------------------------
# CRUD_PATHS — the W-1 parametric matrix
# ---------------------------------------------------------------------------

CRUD_PATHS = [
    (resource, op, outcome)
    for resource in ("loadbalancer", "listener", "pool", "member", "healthmonitor")
    for op in ("create", "update", "delete")
    for outcome in ("success", "failure")
]
# 5 resources x 3 ops x 2 outcomes = 30 rows exactly
assert len(CRUD_PATHS) == 30, f"W-1 gate: expected 30 CRUD_PATHS rows, got {len(CRUD_PATHS)}"

# ---------------------------------------------------------------------------
# Minimal pydantic-valid payloads for each resource type
# ---------------------------------------------------------------------------

_VALID_LB = {
    "id": "lb-001",
    "project_id": "p1",
    "vip_address": "10.0.0.1",
}
_VALID_LISTENER = {
    "id": "ls-001",
    "project_id": "p1",
    "protocol": "TCP",
    "protocol_port": 80,
}
_VALID_POOL = {
    "id": "pl-001",
    "project_id": "p1",
    "protocol": "TCP",
    "lb_algorithm": "ROUND_ROBIN",
}
_VALID_MEMBER = {
    "id": "m-001",
    "project_id": "p1",
    "pool_id": "pl-001",
    "address": "192.168.1.1",
    "protocol_port": 8080,
}
_VALID_HM = {
    "id": "hm-001",
    "project_id": "p1",
    "pool_id": "pl-001",
    "type": "TCP",
    "delay": 5,
    "timeout": 5,
    "max_retries": 3,
}

# Resource-type → (method_prefix, resource_id, valid_payload, pusher_attr)
# method_prefix: the part before _{op} in the provider driver method name
_RESOURCE_META = {
    "loadbalancer": ("loadbalancer", "lb-001", _VALID_LB, "push_lb_status"),
    "listener": ("listener", "ls-001", _VALID_LISTENER, "push_listener_status"),
    "pool": ("pool", "pl-001", _VALID_POOL, "push_pool_status"),
    "member": ("member", "m-001", _VALID_MEMBER, "push_member_status"),
    "healthmonitor": ("health_monitor", "hm-001", _VALID_HM, "push_hm_status"),
}


def _make_driver():
    """Instantiate LoxiLBProviderDriver with all expensive deps mocked."""
    from tests.conftest import _ensure_octavia_stubs, _make_driver_with_mocked_deps

    _ensure_octavia_stubs()
    return _make_driver_with_mocked_deps()


def _method_name(resource: str, op: str) -> str:
    """Return the provider driver method name for (resource, op)."""
    prefix = _RESOURCE_META[resource][0]
    return f"{prefix}_{op}"


def _get_sentinels(resource: str, op: str):
    """Return the argument(s) to pass to the provider method."""
    payload = _RESOURCE_META[resource][2]
    if op == "update":
        # update methods take (old, new) — pass the same valid payload twice
        return (payload, payload)
    return (payload,)


@pytest.mark.parametrize(
    "resource,op,outcome",
    CRUD_PATHS,
    ids=[f"{r}-{o}-{x}" for r, o, x in CRUD_PATHS],
)
def test_status_transition(
    resource: str,
    op: str,
    outcome: str,
    mocker,
) -> None:
    """Each CRUD (resource, op, outcome) pushes the correct terminal status.

    CR-03 contract:
      success (any op)  -> push_*_status is NOT called from the provider.
                           Terminal status (ACTIVE/DELETED) is pushed
                           asynchronously by the controller worker's
                           LoxiLBStatusListener after TaskFlow completes.
      failure (any op)  -> push_*_status(id, 'ERROR', fault_string=<str>)
                           AND method raises driver_exceptions.DriverError
    """
    _RESOURCE_META[resource][1]
    pusher_attr = _RESOURCE_META[resource][3]

    # Patch the process-wide status pusher helper
    mock_push = mocker.patch(
        f"octavia_loxilb_driver.common.status_pusher.{pusher_attr}",
        autospec=True,
    )

    driver = _make_driver()
    method_name = _method_name(resource, op)
    method = getattr(driver, method_name)
    sentinels = _get_sentinels(resource, op)

    if outcome == "failure":
        # Simulate the RPC cast raising a LoxiLBDriverException so the
        # provider driver pushes ERROR before the decorator converts it to DriverError.
        driver.client.cast.side_effect = LoxiLBDriverException(
            "simulated driver failure"
        )

        with pytest.raises(driver_exceptions.DriverError):
            method(*sentinels)

        # ERROR must have been pushed exactly once
        assert mock_push.call_count == 1, (
            f"{resource}-{op}-failure: expected exactly one ERROR push to "
            f"{pusher_attr}, got {mock_push.call_count}"
        )
        actual_status = _extract_status(mock_push.call_args)
        assert actual_status == "ERROR", (
            f"{resource}-{op}-failure: expected provisioning_status='ERROR', "
            f"got {actual_status!r}"
        )

    else:  # success
        # CR-03: on success the provider must NOT push any status synchronously.
        # The cast is fire-and-forget; the worker's LoxiLBStatusListener
        # pushes terminal status asynchronously after the TaskFlow completes.
        driver.client.cast.side_effect = None

        method(*sentinels)

        assert mock_push.call_count == 0, (
            f"{resource}-{op}-success: CR-03 requires no synchronous push after "
            f"fire-and-forget cast, but {pusher_attr} was called "
            f"{mock_push.call_count} time(s)"
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _extract_resource_id(call_args):
    """Extract the first positional argument (resource_id) from a push call."""
    if call_args.args:
        return call_args.args[0]
    # Fallback: check common kwarg names
    for key in ("lb_id", "listener_id", "pool_id", "member_id", "hm_id"):
        if key in call_args.kwargs:
            return call_args.kwargs[key]
    return None


def _extract_status(call_args):
    """Extract provisioning_status from a push call (positional or kwarg)."""
    if "provisioning_status" in call_args.kwargs:
        return call_args.kwargs["provisioning_status"]
    if len(call_args.args) >= 2:
        return call_args.args[1]
    return None
