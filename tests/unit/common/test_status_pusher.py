# tests/unit/common/test_status_pusher.py
"""Tests for ``octavia_loxilb_driver.common.status_pusher`` (D-50/D-51).

The module under test does not exist yet; Plan 03-02 lands it. These tests
are RED scaffolds — they fail at import time today and turn GREEN when
status_pusher.py is added with:

  * ``push_lb_status(lb_id, provisioning_status, ...)`` — and the four sibling
    helpers (``push_listener_status``, ``push_pool_status``,
    ``push_member_status``, ``push_hm_status``).
  * A tenacity-decorated ``_push`` that retries 3x on
    ``octavia_lib.api.drivers.exceptions.UpdateStatusError``.
  * Retry-then-warn-and-continue semantics (Pitfall 3): after 3 attempts the
    helper logs WARNING and returns None — must NOT propagate
    UpdateStatusError to the caller.
  * A lazily-initialised module-level ``_DRIVER_LIBRARY`` singleton built on
    first call.
"""

from __future__ import annotations

import logging

import pytest
from octavia_lib.api.drivers import exceptions as driver_exceptions


def test_push_lb_status_swallows_after_3_retries(caplog, mocker) -> None:
    """After 3 retries on UpdateStatusError, helper logs WARNING and returns None.

    This guards Pitfall 3: a transient DriverLibrary failure must NOT propagate
    out of ``push_lb_status`` and tear down the taskflow engine.
    """
    # Patch DriverLibrary.update_loadbalancer_status to always raise.
    mocked_update = mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        side_effect=driver_exceptions.UpdateStatusError(
            fault_string="transient DriverAgent failure"
        ),
    )

    # Import (will fail today — RED signal until Plan 03-02).
    from octavia_loxilb_driver.common import status_pusher

    caplog.set_level(logging.WARNING, logger="octavia_loxilb_driver.common.status_pusher")

    result = status_pusher.push_lb_status(
        lb_id="lb-001", provisioning_status="ACTIVE"
    )

    assert result is None, (
        f"push_lb_status must swallow UpdateStatusError, got result={result!r}"
    )
    assert mocked_update.call_count == 3, (
        f"tenacity must run exactly 3 attempts; got {mocked_update.call_count}"
    )
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings, (
        "push_lb_status must log a WARNING after 3 failed attempts"
    )


def test_push_lb_status_succeeds_on_second_attempt(caplog, mocker) -> None:
    """First call raises, second succeeds → no warning, exactly 2 calls."""
    update_call_log: list[None] = []

    def _fake_update(payload):
        update_call_log.append(None)
        if len(update_call_log) == 1:
            raise driver_exceptions.UpdateStatusError(
                fault_string="first attempt fails"
            )
        return None

    mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        side_effect=_fake_update,
    )

    from octavia_loxilb_driver.common import status_pusher

    caplog.set_level(logging.WARNING, logger="octavia_loxilb_driver.common.status_pusher")

    result = status_pusher.push_lb_status(
        lb_id="lb-001", provisioning_status="ACTIVE"
    )
    assert result is None
    assert len(update_call_log) == 2, (
        f"Expected exactly 2 attempts; got {len(update_call_log)}"
    )
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert not warnings, (
        f"No WARNING should be logged on retry success; got {warnings!r}"
    )


def test_push_lb_status_success_path_calls_update_once(mocker) -> None:
    """Test 1 — success path.

    ``push_lb_status('lb-001', 'ACTIVE')`` calls
    ``DriverLibrary.update_loadbalancer_status`` EXACTLY ONCE with the
    minimal loadbalancers payload when the mocked DriverLibrary succeeds.
    """
    mocked_update = mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        return_value=None,
    )

    from octavia_loxilb_driver.common import status_pusher

    result = status_pusher.push_lb_status(
        lb_id="lb-001", provisioning_status="ACTIVE"
    )

    assert result is None
    assert mocked_update.call_count == 1, (
        f"update_loadbalancer_status must be called exactly once on the "
        f"success path; got {mocked_update.call_count}"
    )
    (payload,) = mocked_update.call_args.args
    assert payload == {
        "loadbalancers": [{"id": "lb-001", "provisioning_status": "ACTIVE"}]
    }, f"unexpected success-path payload: {payload!r}"


def test_push_lb_status_operating_status_kwarg_inclusion(mocker) -> None:
    """Test 5 — operating_status kwarg.

    Supplying ``operating_status='ONLINE'`` adds the key to the resource
    dict; omitting the kwarg omits the key entirely.
    """
    mocked_update = mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        return_value=None,
    )

    from octavia_loxilb_driver.common import status_pusher

    # With operating_status -> key present.
    status_pusher.push_lb_status(
        lb_id="lb-001", provisioning_status="ACTIVE", operating_status="ONLINE"
    )
    (with_payload,) = mocked_update.call_args.args
    with_resource = with_payload["loadbalancers"][0]
    assert with_resource.get("operating_status") == "ONLINE", (
        f"operating_status must be included when supplied; got {with_resource!r}"
    )

    mocked_update.reset_mock()

    # Without operating_status -> key absent.
    status_pusher.push_lb_status(lb_id="lb-002", provisioning_status="ACTIVE")
    (without_payload,) = mocked_update.call_args.args
    without_resource = without_payload["loadbalancers"][0]
    assert "operating_status" not in without_resource, (
        f"operating_status key must be omitted when not supplied; "
        f"got {without_resource!r}"
    )


@pytest.mark.parametrize(
    ("push_fn_name", "resource_id", "expected_key"),
    [
        ("push_listener_status", "ls-001", "listeners"),
        ("push_pool_status", "pl-001", "pools"),
        ("push_member_status", "m-001", "members"),
        ("push_hm_status", "hm-001", "healthmonitors"),
    ],
)
def test_sibling_helpers_build_correct_payload_key(
    mocker, push_fn_name, resource_id, expected_key
) -> None:
    """Test 6 — the other 4 helpers build the correct top-level payload key.

    All five helpers route through the SAME
    ``DriverLibrary.update_loadbalancer_status`` method (confirmed by reading
    status_pusher.py); they differ only by the top-level payload key. Verified
    by inspecting the mocked method's call args.
    """
    mocked_update = mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        return_value=None,
    )

    from octavia_loxilb_driver.common import status_pusher

    push_fn = getattr(status_pusher, push_fn_name)
    result = push_fn(resource_id, "ACTIVE")

    assert result is None
    assert mocked_update.call_count == 1
    (payload,) = mocked_update.call_args.args
    assert list(payload.keys()) == [expected_key], (
        f"{push_fn_name} must build top-level key {expected_key!r}; "
        f"got keys {list(payload.keys())!r}"
    )
    assert payload[expected_key] == [
        {"id": resource_id, "provisioning_status": "ACTIVE"}
    ], f"{push_fn_name} built unexpected resource payload: {payload!r}"


def test_driver_library_singleton_lazy_init(mocker) -> None:
    """``_DRIVER_LIBRARY`` is None before first push, non-None after.

    Lazy init avoids the DriverLibrary connecting to the Octavia driver-agent
    UNIX socket at module-import time (which would fail in unit-test
    environments where the socket does not exist).
    """
    # Patch DriverLibrary class so the real socket-opening __init__ never runs.
    mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary",
        autospec=True,
    )
    mocker.patch(
        "octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status",
        return_value=None,
    )

    # Re-import status_pusher fresh so the module-level singleton starts as None.
    import importlib

    import octavia_loxilb_driver.common.status_pusher as sp

    importlib.reload(sp)

    assert sp._DRIVER_LIBRARY is None, (
        "Module-level _DRIVER_LIBRARY must be None before first push"
    )

    sp.push_lb_status(lb_id="lb-001", provisioning_status="ACTIVE")

    assert sp._DRIVER_LIBRARY is not None, (
        "_DRIVER_LIBRARY must be lazily initialised on first push_* call"
    )
