"""Unit tests for driver-port cleanup on the A/S failover dead-node reap (#47).

``AmphoraStyleStrategy._teardown_dead_node`` is the second VM-delete site that
historically bypassed the loxilb-base-* port cleanup (the first being
``LoxiLBComputeDelete.execute``; the create-revert path is covered in
``test_compute_delete_port_cleanup.py``). When an A/S failover reaps the dead
node, Nova does not auto-delete the externally-created ``loxilb-base-*`` /
``loxilb-member-port-*`` ports attached to that VM, so they orphan (device_owner
empty, status DOWN) and pin the tenant data subnet -> Neutron 409 Conflict on
delete_network/delete_subnet (live-observed orphan loxilb-base-* ports on box
54.116.140.40).

These tests drive ``_teardown_dead_node`` directly with a positively-identified
dead server and assert that:
  - the driver port-cleanup helper is invoked for the dead server BEFORE
    delete_vm (ports must be enumerable while the VM still exists),
  - foreign ports are never deleted at this layer (the strategy delegates ALL
    port matching to the helper, and only ever passes it the dead server id —
    so the foreign-untouched guarantee lives in the helper, asserted in
    test_compute_delete_port_cleanup.py),
  - a failed port-cleanup is best-effort: delete_vm still runs.
"""

import unittest
from unittest.mock import MagicMock, patch

# Reuse the existing strategy-test harness: importing it installs the minimal
# octavia stub in sys.modules (via its module-level _install_octavia_stub() call)
# and gives us _make_strategy / _server_with_idx so the strategy can be
# constructed in the local dev env where octavia is not installed.
from octavia_loxilb_driver.tests.unit.strategy import test_amphora_style

# Borrow the parent harness's _make_strategy WITHOUT subclassing its TestCase
# (which would re-discover + re-run all 50+ parent test methods under this
# module). _make_strategy only needs ``self.addCleanup`` + a few instance attrs,
# so we call it as an unbound function bound to our own TestCase instance.
_make_strategy = test_amphora_style.TestAmphoraStyleStrategy._make_strategy


class TestTeardownDeadNodePortCleanup(unittest.TestCase):
    def setUp(self):
        # _make_strategy starts patch()es and registers self.addCleanup(p.stop),
        # so binding it to THIS TestCase ties the patch teardowns to our
        # lifecycle.
        self.strategy = _make_strategy(self)

        self.lb_id = "lb-teardown-1"
        self.dead_idx = 0
        self.intent = MagicMock()
        self.intent.id = self.lb_id

        # A dead server positively stamped --self == dead_idx so
        # _teardown_dead_node reaches the delete path (positive identity branch).
        self.dead_server = MagicMock()
        self.dead_server.id = "srv-dead-abc"

    def _drive(self, mock_sdk):
        """Wire the strategy-module openstack_sdk_utils mock for a positive
        dead-node identity and run _teardown_dead_node."""
        mock_sdk.list_loxilb_servers_for_lb.return_value = [self.dead_server]
        # get_server_self_idx(dead_server) == dead_idx -> positive identity.
        mock_sdk.get_server_self_idx.side_effect = (
            lambda srv: self.dead_idx if srv is self.dead_server else None
        )
        conn = MagicMock()
        self.strategy._teardown_dead_node(self.intent, self.dead_idx, conn)
        return conn

    def test_teardown_deletes_driver_ports_before_vm(self):
        """The dead node's driver ports are cleaned up BEFORE delete_vm, and the
        helper is called with exactly (conn, dead_server_id) — no port id leaks
        into delete_vm (foreign-untouched guarantee delegated to the helper)."""
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            conn = self._drive(mock_sdk)

            # Call-order: cleanup BEFORE delete_vm (both are children of mock_sdk,
            # so mock_sdk.mock_calls is a single ordered timeline).
            names = [c[0] for c in mock_sdk.mock_calls]
            self.assertIn("delete_loxilb_ports_for_server", names)
            self.assertIn("delete_vm", names)
            self.assertLess(
                names.index("delete_loxilb_ports_for_server"),
                names.index("delete_vm"),
                "port cleanup must run before delete_vm",
            )

            # Exactly (conn, dead_server_id) — no port id is passed to delete_vm.
            mock_sdk.delete_loxilb_ports_for_server.assert_called_once_with(
                conn, self.dead_server.id
            )
            mock_sdk.delete_vm.assert_called_once_with(conn, self.dead_server.id)

    def test_teardown_port_cleanup_failure_does_not_block_vm_delete(self):
        """Best-effort: a raising port-cleanup must NOT abort the VM delete."""
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.delete_loxilb_ports_for_server.side_effect = Exception(
                "neutron boom"
            )
            conn = self._drive(mock_sdk)

            mock_sdk.delete_loxilb_ports_for_server.assert_called_once_with(
                conn, self.dead_server.id
            )
            mock_sdk.delete_vm.assert_called_once_with(conn, self.dead_server.id)


if __name__ == "__main__":
    unittest.main()
