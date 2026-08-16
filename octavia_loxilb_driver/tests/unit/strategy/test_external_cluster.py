"""ExternalClusterStrategy unit tests — Plan 04-03.

Covers EXT-02, EXT-03, EXT-04, RUNTIME-09, RUNTIME-10.
"""
import unittest
import unittest.mock
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from octavia_lib.api.drivers import exceptions as driver_exceptions


class TestExternalClusterStrategy(unittest.TestCase):
    """Unit tests for ExternalClusterStrategy failover, heartbeat and EXT-04."""

    def setUp(self):
        """Set up a strategy instance with mock dependencies."""
        self.api_client = MagicMock()
        self.config = MagicMock()

        # resource_mapper is ResourceMappingStore; mock with_lb_locked as a
        # context manager that yields a session mock.
        self.resource_mapper = MagicMock()
        session_mock = MagicMock()

        @contextmanager
        def _with_lb_locked(service_name):
            yield session_mock

        self.resource_mapper.with_lb_locked = _with_lb_locked
        self.resource_mapper.query_by_vip_port_proto = MagicMock(return_value=None)

        # Patch StateReconciler before instantiating the strategy so __init__
        # uses the mock class (not the real one).
        self._sr_patcher = patch(
            "octavia_loxilb_driver.strategy.external_cluster.sr_module"
        )
        self.mock_sr_module = self._sr_patcher.start()
        self.mock_reconciler = MagicMock()
        self.mock_sr_module.StateReconciler.return_value = self.mock_reconciler

        from octavia_loxilb_driver.strategy.external_cluster import (
            ExternalClusterStrategy,
        )

        self.strategy = ExternalClusterStrategy(
            api_client=self.api_client,
            resource_mapper=self.resource_mapper,
            config=self.config,
        )

    def tearDown(self):
        self._sr_patcher.stop()

    # ------------------------------------------------------------------
    # Helper: make a minimal LoadBalancer intent mock
    # ------------------------------------------------------------------

    def _make_intent(self, listeners=None, project_id="tenant-A", lb_id="lb-1234"):
        intent = MagicMock()
        intent.id = lb_id
        intent.project_id = project_id
        intent.vip_address = "10.0.0.1"
        intent.listeners = listeners if listeners is not None else []
        return intent

    def _make_listener(self, protocol_port=80, protocol="TCP"):
        listener = MagicMock()
        listener.protocol_port = protocol_port
        listener.protocol = protocol
        return listener

    # ------------------------------------------------------------------
    # Test 1 (EXT-03 / RUNTIME-10): failover pushes ACTIVE + ONLINE
    # ------------------------------------------------------------------

    def test_failover_pushes_active(self):
        """EXT-03/RUNTIME-10: failover must push ACTIVE + ONLINE via status_pusher."""
        with patch(
            "octavia_loxilb_driver.strategy.external_cluster.status_pusher"
        ) as mock_pusher:
            self.strategy.failover("lb-1234")
            mock_pusher.push_lb_status.assert_called_once()
            call_kwargs = mock_pusher.push_lb_status.call_args
            # lb_id positional
            self.assertEqual(call_kwargs.args[0], "lb-1234")
            # provisioning_status must be ACTIVE
            from octavia_lib.common import constants as lib_consts

            self.assertEqual(
                call_kwargs.kwargs.get("provisioning_status")
                or call_kwargs.args[1],
                lib_consts.ACTIVE,
            )
            # operating_status must be ONLINE
            self.assertEqual(
                call_kwargs.kwargs.get("operating_status"), lib_consts.ONLINE
            )

    # ------------------------------------------------------------------
    # Test 2 (EXT-03): failover must NOT call api_client
    # ------------------------------------------------------------------

    def test_failover_does_not_call_api_client(self):
        """External cluster is operator-managed; failover must never touch api_client."""
        with patch(
            "octavia_loxilb_driver.strategy.external_cluster.status_pusher"
        ):
            self.strategy.failover("lb-1234")
        self.api_client.assert_not_called()

    # ------------------------------------------------------------------
    # Test 3 (RUNTIME-09): heartbeat calls api_client.health_check()
    # ------------------------------------------------------------------

    def test_heartbeat_calls_health_check(self):
        """RUNTIME-09: heartbeat must probe liveness via api_client.health_check()."""
        self.api_client.health_check.return_value = True
        intent = self._make_intent()
        self.strategy.heartbeat(intent)
        self.api_client.health_check.assert_called_once()

    # ------------------------------------------------------------------
    # Test 4: heartbeat returns ONLINE when health_check() is True
    # ------------------------------------------------------------------

    def test_heartbeat_returns_online(self):
        """heartbeat returns ONLINE when health_check() returns True."""
        from octavia_lib.common import constants as lib_consts

        self.api_client.health_check.return_value = True
        intent = self._make_intent()
        result = self.strategy.heartbeat(intent)
        self.assertEqual(result, lib_consts.ONLINE)

    # ------------------------------------------------------------------
    # Test 5: heartbeat returns OFFLINE when health_check() is False
    # ------------------------------------------------------------------

    def test_heartbeat_returns_offline_on_false(self):
        """heartbeat returns OFFLINE when health_check() returns False."""
        from octavia_lib.common import constants as lib_consts

        self.api_client.health_check.return_value = False
        intent = self._make_intent()
        result = self.strategy.heartbeat(intent)
        self.assertEqual(result, lib_consts.OFFLINE)

    # ------------------------------------------------------------------
    # Test 6: heartbeat returns OFFLINE when health_check() raises
    # ------------------------------------------------------------------

    def test_heartbeat_returns_offline_on_exception(self):
        """heartbeat returns OFFLINE on any exception from health_check()."""
        from octavia_lib.common import constants as lib_consts

        self.api_client.health_check.side_effect = RuntimeError("conn refused")
        intent = self._make_intent()
        result = self.strategy.heartbeat(intent)
        self.assertEqual(result, lib_consts.OFFLINE)

    # ------------------------------------------------------------------
    # Test 7: heartbeat logs 'loxilb:external-cluster heartbeat probe failed'
    # ------------------------------------------------------------------

    def test_heartbeat_logs_on_exception(self):
        """heartbeat must log 'loxilb:external-cluster heartbeat probe failed'."""
        self.api_client.health_check.side_effect = RuntimeError("timeout")
        intent = self._make_intent()
        with patch(
            "octavia_loxilb_driver.strategy.external_cluster.LOG"
        ) as mock_log:
            self.strategy.heartbeat(intent)
            # Check that at least one warning call contains the expected message
            logged = False
            for c in mock_log.warning.call_args_list:
                if "heartbeat probe failed" in str(c):
                    logged = True
                    break
            self.assertTrue(
                logged,
                "Expected warning log containing 'heartbeat probe failed'",
            )

    # ------------------------------------------------------------------
    # Test 8 (EXT-02 / D-12): heartbeat calls validate_resource_consistency
    # ------------------------------------------------------------------

    def test_heartbeat_calls_reconciler(self):
        """EXT-02/D-12: heartbeat must call validate_resource_consistency(intent.id)."""
        self.api_client.health_check.return_value = True
        intent = self._make_intent(lb_id="lb-abcd")
        self.strategy.heartbeat(intent)
        self.mock_reconciler.validate_resource_consistency.assert_called_once_with(
            "lb-abcd"
        )

    # ------------------------------------------------------------------
    # Test 9 (D-11): heartbeat must NOT push a non-None provisioning_status
    # ------------------------------------------------------------------

    def test_heartbeat_no_provisioning_status(self):
        """D-11: heartbeat returns operating_status only; caller pushes status."""
        self.api_client.health_check.return_value = True
        intent = self._make_intent()
        with patch(
            "octavia_loxilb_driver.strategy.external_cluster.status_pusher"
        ) as mock_pusher:
            self.strategy.heartbeat(intent)
        # heartbeat itself must NOT call push_lb_status at all — it only returns
        # operating_status; the HeartbeatService caller does the push.
        mock_pusher.push_lb_status.assert_not_called()

    # ------------------------------------------------------------------
    # Test 10 (EXT-04/D-06 — B1 fix): cross-tenant VIP collision raises error
    # ------------------------------------------------------------------

    def test_bootstrap_collision_raises_for_different_project(self):
        """EXT-04/D-06: cross-tenant collision on (vip, port, proto) raises UnsupportedOptionError.

        CR-03 fix: the proto arg passed to query_by_vip_port_proto must be the
        LoxiLB-collapsed lowercase form ("tcp") — NOT the raw Octavia protocol
        string ("TCP").  loxilb_collapsed_protocol is always stored lowercase per
        PROTOCOL_MAP; querying with uppercase "TCP" caused a SQL mismatch and
        made the EXT-04 guard a no-op for all real-world protocols.
        """
        # Row owned by a different tenant
        existing_row = MagicMock()
        existing_row.project_id = "tenant-B"
        self.resource_mapper.query_by_vip_port_proto.return_value = existing_row

        listener = self._make_listener(protocol_port=80, protocol="TCP")
        intent = self._make_intent(listeners=[listener], project_id="tenant-A")
        # vip_port_id is a UUID — must NOT be used as port
        intent.vip_port_id = "some-neutron-uuid-1234"

        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.strategy.bootstrap(intent)

        # CR-03 fix: verify the collision check used:
        #   - integer 80 (listener.protocol_port), NOT intent.vip_port_id UUID
        #   - lowercase "tcp" (LoxiLB-collapsed form), NOT uppercase "TCP"
        # WR-01 fix: query_by_vip_port_proto must receive the locked session
        # so the SELECT runs inside the FOR UPDATE window (not a fresh snapshot).
        self.resource_mapper.query_by_vip_port_proto.assert_called_once_with(
            "10.0.0.1", 80, "tcp", session=unittest.mock.ANY
        )

    # ------------------------------------------------------------------
    # Test 11 (EXT-04/D-06): same project — no raise
    # ------------------------------------------------------------------

    def test_bootstrap_no_collision_same_project(self):
        """EXT-04/D-06: same project_id — bootstrap proceeds without raising."""
        existing_row = MagicMock()
        existing_row.project_id = "tenant-A"
        self.resource_mapper.query_by_vip_port_proto.return_value = existing_row

        listener = self._make_listener(protocol_port=80, protocol="TCP")
        intent = self._make_intent(listeners=[listener], project_id="tenant-A")
        # Must not raise
        self.strategy.bootstrap(intent)

    # ------------------------------------------------------------------
    # Test 12 (EXT-04/D-06): empty listeners — skip check entirely
    # ------------------------------------------------------------------

    def test_bootstrap_empty_listeners_skips_check(self):
        """EXT-04/D-06: no listeners → collision check is skipped entirely."""
        intent = self._make_intent(listeners=[])
        self.strategy.bootstrap(intent)
        self.resource_mapper.query_by_vip_port_proto.assert_not_called()

    # ------------------------------------------------------------------
    # Test 13 (EXT-04/D-06): collision check runs inside with_lb_locked
    # ------------------------------------------------------------------

    def test_bootstrap_collision_check_inside_lock(self):
        """EXT-04/D-06: query_by_vip_port_proto executes inside with_lb_locked context."""
        call_order = []

        @contextmanager
        def tracking_lock(service_name):
            call_order.append("lock_enter")
            yield MagicMock()
            call_order.append("lock_exit")

        self.resource_mapper.with_lb_locked = tracking_lock

        def tracking_query(vip, port, proto, session=None):
            # WR-01 fix: accept optional session= kwarg passed by _check_vip_collision
            call_order.append("query")
            return None  # no collision

        self.resource_mapper.query_by_vip_port_proto = tracking_query

        listener = self._make_listener(protocol_port=443, protocol="TCP")
        intent = self._make_intent(listeners=[listener], project_id="tenant-A")
        self.strategy.bootstrap(intent)

        # query must happen BETWEEN lock_enter and lock_exit
        self.assertIn("lock_enter", call_order)
        self.assertIn("query", call_order)
        self.assertIn("lock_exit", call_order)
        lock_idx = call_order.index("lock_enter")
        query_idx = call_order.index("query")
        unlock_idx = call_order.index("lock_exit")
        self.assertLess(lock_idx, query_idx, "query must be after lock_enter")
        self.assertLess(query_idx, unlock_idx, "query must be before lock_exit")
