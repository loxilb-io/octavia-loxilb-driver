"""Regression test for bug #34: single-endpoint poison-and-stall.

Live root cause (debug/listener-update-vm-unreachable.md):
The per-LB loxilb VM client has exactly ONE endpoint. When that endpoint
emits a transient ``ConnectionError`` (loxilb still booting), ``_make_request``
marks it unhealthy and ``_recover_endpoints`` then refuses to re-probe it for a
hardcoded 60s. With the only endpoint poisoned, ``_get_current_endpoint`` raises
``LoxiLBClusterException("No healthy endpoints available")`` on every subsequent
call for a full 60s — injecting a mandatory ~60s stall into the bootstrap health
poll and into every sub-resource op. Stacked across a tempest class's serial
create+update ops this blows the 300s ACTIVE budget → LB stuck PENDING_UPDATE.

The fix: when ALL endpoints are unhealthy there is no node to fail over to, so
recovery must NOT be gated by the 60s timer — the only endpoint must be eligible
for an immediate retry. (Multi-endpoint steady-state failover behaviour, where
at least one OTHER endpoint is healthy, is preserved.)
"""

from unittest import mock

import requests
from oslo_config import cfg

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.tests.unit import base

CONF = cfg.CONF


class TestSingleEndpointRecovery(base.TestCase):
    """bug #34 — single-endpoint clients must not self-poison for 60s."""

    def setUp(self):
        super().setUp()
        self.session_mock = mock.MagicMock()
        self.session_patch = mock.patch(
            "requests.Session", return_value=self.session_mock
        )
        self.session_patch.start()
        self.addCleanup(self.session_patch.stop)

        self.client = LoxiLBAPIClient()
        # Point the client at a single per-LB VM endpoint, as _vm_api_client /
        # LoxiLBHealthPoll do at runtime.
        self.client.endpoints = self.client._parse_endpoints(
            ["http://192.168.0.94:11111"]
        )
        self.client.current_endpoint_index = 0
        self.session_mock.request.reset_mock(return_value=True, side_effect=True)

    def _ok_response(self):
        # health_check() requires a non-empty status dict (len > 0).
        resp = mock.MagicMock()
        resp.status_code = 200
        resp.content = b'{"status": "ok"}'
        resp.json.return_value = {"status": "ok"}
        return resp

    def test_single_endpoint_recovers_immediately_after_transient_refusal(self):
        """First call refused → endpoint marked unhealthy; the NEXT call must
        re-probe the only endpoint immediately (no 60s stall, no
        'No healthy endpoints available')."""
        # First attempt: connection refused (loxilb still booting). _make_request
        # has its own tenacity(stop_after_attempt(3)) so it will retry within the
        # call; force all sub-attempts to refuse, then succeed on the next call.
        self.session_mock.request.side_effect = requests.exceptions.ConnectionError(
            "Connection refused"
        )
        # health_check swallows the failure and returns False.
        self.assertFalse(self.client.health_check())
        # The sole endpoint is now marked unhealthy.
        self.assertFalse(self.client.endpoints[0]["healthy"])

        # Simulate the very next poll iteration ~5s later — well within the 60s
        # recovery gate. loxilb is now up: every request returns 200.
        # _make_request uses session.request; _recover_endpoints' re-probe
        # (_check_endpoint_health) uses session.get — wire both to 200.
        self.session_mock.request.side_effect = None
        self.session_mock.request.return_value = self._ok_response()
        self.session_mock.get.side_effect = None
        self.session_mock.get.return_value = self._ok_response()

        # With the fix, _recover_endpoints recognises that ALL endpoints are
        # unhealthy and re-enables the only one immediately, so health_check
        # succeeds without waiting 60s.
        self.assertTrue(
            self.client.health_check(),
            "single-endpoint client failed to recover its only endpoint within "
            "the 60s gate — bug #34 poison-and-stall is still present",
        )
