"""Regression tests for bug #44 (GAP-LX-006 cascade-delete 501 wedge).

Root cause: ``LoxiLBProviderDriver.loadbalancer_delete`` ran the create/update
option-support gate (``validate_loxilb_compatible``) on the DELETE path. tempest
always creates listeners with ``connection_limit=200``; the gate (case-9b,
GAP-LX-006/GAP-LX-026) raised ``UnsupportedOptionError`` -> octavia-api returned
HTTP 501 on ``DELETE ...?cascade=True`` -> the LB was never torn down -> the
resource wedged PENDING -> retried deletes returned 409 Conflict. This broke
``tearDownClass`` for 12 API + scenario classes.

Fix: deletion must tear down whatever exists regardless of stored option
support. The gate is a CREATE/UPDATE admission concern only and must NOT run on
the delete/cascade path. CREATE/UPDATE policy (GAP-LX-026 rejection of
connection_limit != -1) is unchanged.
"""
import unittest
from unittest.mock import MagicMock, patch

import octavia_lib.api.drivers.exceptions as driver_exceptions

from octavia_loxilb_driver.driver.provider_driver import LoxiLBProviderDriver
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.translators.gate import (
    validate_loxilb_compatible,
)


def _lb_dict_with_connlimit_listener(conn_limit=200):
    """A LoadBalancer dict (clean-dict shape) carrying one listener whose
    connection_limit is the tempest default (200) — i.e. an option the
    create/update gate rejects (GAP-LX-006/GAP-LX-026)."""
    return {
        "loadbalancer_id": "lb-conn-200",
        "project_id": "proj-1",
        "vip_address": "10.0.0.5",
        "listeners": [
            {
                "listener_id": "lst-conn-200",
                "project_id": "proj-1",
                "protocol": "HTTP",
                "protocol_port": 80,
                "connection_limit": conn_limit,
            }
        ],
    }


def _make_driver_without_init():
    """Construct a provider driver without the heavy __init__ (config/RPC/SDK).

    Only the attributes ``loadbalancer_delete`` touches are injected: a mock RPC
    client and a mock metrics recorder.
    """
    drv = LoxiLBProviderDriver.__new__(LoxiLBProviderDriver)
    drv.client = MagicMock()
    drv.metrics = MagicMock()
    return drv


class TestGateStillRejectsConnLimitOnCreateUpdate(unittest.TestCase):
    """Regression guard: the create/update gate MUST still reject
    connection_limit != -1 (GAP-LX-026 unchanged)."""

    def test_gate_raises_on_connection_limit_200(self):
        intent = LoadBalancer.from_octavia(_lb_dict_with_connlimit_listener(200))
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(intent)

    def test_gate_accepts_connection_limit_unlimited(self):
        intent = LoadBalancer.from_octavia(_lb_dict_with_connlimit_listener(-1))
        # Should NOT raise — unlimited is the only supported value.
        self.assertIsNone(validate_loxilb_compatible(intent))


class TestLoadBalancerDeleteDoesNotGate(unittest.TestCase):
    """The DELETE/cascade path must NOT run option-support validation."""

    @patch("octavia_loxilb_driver.driver.provider_driver.status_pusher")
    def test_cascade_delete_with_connlimit_listener_does_not_raise(
        self, _mock_status
    ):
        drv = _make_driver_without_init()
        lb = _lb_dict_with_connlimit_listener(200)

        # Must NOT raise UnsupportedOptionError (the wedge bug) and must
        # dispatch the delete to the worker.
        drv.loadbalancer_delete(lb, cascade=True)

        drv.client.cast.assert_called_once()
        args, kwargs = drv.client.cast.call_args
        self.assertIn("delete_load_balancer", args)
        self.assertTrue(kwargs.get("cascade"))

    @patch("octavia_loxilb_driver.driver.provider_driver.status_pusher")
    def test_noncascade_delete_with_connlimit_listener_does_not_raise(
        self, _mock_status
    ):
        drv = _make_driver_without_init()
        lb = _lb_dict_with_connlimit_listener(200)

        drv.loadbalancer_delete(lb, cascade=False)

        drv.client.cast.assert_called_once()
        args, kwargs = drv.client.cast.call_args
        self.assertIn("delete_load_balancer", args)
        self.assertFalse(kwargs.get("cascade"))


if __name__ == "__main__":
    unittest.main()
