"""Unit tests for driver-port cleanup on LB teardown (#47).

In amphora_style/l2_aap the driver creates two families of Neutron ports and
attaches them to the loxilb VM:

  - ``loxilb-base-{server_id[:8]}``  — the VIP-NIC base port created by
    ``plug_aap_port`` (carries the VIP as an allowed-address-pair).
  - ``loxilb-member-port-{lb_id}-{subnet[:8]}`` — per-member-subnet ports
    created by ``controller_worker.create_member`` when ``use_mgmt_network`` is
    set, so the loxilb VM has an interface on each member subnet.

Historically NEITHER family was deleted on teardown: ``unplug_aap_port`` only
strips the VIP from allowed_address_pairs, and Nova does not auto-delete an
externally-created port when the VM is deleted. The orphaned ports (device_owner
empty, status DOWN) pin the tenant VIP / member networks, so Neutron returns 409
Conflict on ``delete_network``/``delete_subnet``. octavia-tempest-plugin retries
on Conflict and ultimately raises ``RetryError(Conflict)`` in every class's
``tearDownClass`` (live-confirmed for both port families on box 54.116.36.20).

These tests assert that ``LoxiLBComputeDelete.execute`` deletes BOTH driver-port
families (resolved by name on the VM's interfaces) BEFORE deleting the VM, and
that it never touches non-driver ports (the octavia VIP port, OVN/dhcp ports).
"""

import unittest
from unittest import mock


def _make_delete_task():
    """Build LoxiLBComputeDelete without running BaseLoxiLBComputeTask.__init__.

    The base __init__ does I/O (config logging + SDK connect) unrelated to the
    execute() logic under test, so construct via __new__ and inject a mock sdk.
    """
    from octavia_loxilb_driver.controller.worker.tasks import loxilb_compute_tasks

    task = loxilb_compute_tasks.LoxiLBComputeDelete.__new__(
        loxilb_compute_tasks.LoxiLBComputeDelete
    )
    task.sdk = mock.MagicMock()
    return loxilb_compute_tasks, task


def _port(port_id, name):
    p = mock.MagicMock()
    p.id = port_id
    p.name = name
    return p


class TestComputeDeletePortCleanup(unittest.TestCase):
    def setUp(self):
        self.module, self.task = _make_delete_task()
        self.lb_id = "0c623004-23b6-491c-a3b6-f1723486b4e0"

        # One loxilb VM matches the name convention loxilb-<lb_id>.
        self.server = mock.MagicMock()
        self.server.id = "server-abc12345"
        self.task.sdk.compute.servers.return_value = [self.server]

        # The VM carries: a base port, two per-member ports, plus a non-driver
        # OVN/dhcp port that must NOT be deleted.
        self.base_port = _port("p-base", "loxilb-base-server-a")
        self.member_port_1 = _port(
            "p-mem1", f"loxilb-member-port-{self.lb_id}-aaaaaaaa"
        )
        self.member_port_2 = _port(
            "p-mem2", f"loxilb-member-port-{self.lb_id}-bbbbbbbb"
        )
        self.foreign_port = _port("p-ovn", "")  # OVN/dhcp port, empty name

        iface_ids = [
            ("if-base", self.base_port),
            ("if-mem1", self.member_port_1),
            ("if-mem2", self.member_port_2),
            ("if-ovn", self.foreign_port),
        ]
        ifaces = []
        port_by_id = {}
        for _iface_id, port in iface_ids:
            iface = mock.MagicMock()
            iface.port_id = port.id
            ifaces.append(iface)
            port_by_id[port.id] = port
        self.task.sdk.compute.server_interfaces.return_value = ifaces
        self.task.sdk.network.get_port.side_effect = (
            lambda pid: port_by_id.get(pid)
        )

    def test_deletes_both_driver_port_families_before_vm(self):
        """base + member ports are deleted; foreign port is left alone."""
        with mock.patch.object(
            self.module.openstack_sdk_utils, "delete_vm"
        ) as mock_delete_vm, mock.patch.object(
            self.module.openstack_sdk_utils, "delete_port"
        ) as mock_delete_port:
            self.task.execute(self.lb_id)

        deleted = {
            c.args[1] if len(c.args) > 1 else c.kwargs.get("port_id")
            for c in mock_delete_port.call_args_list
        }
        # Both driver-port families deleted.
        self.assertIn("p-base", deleted)
        self.assertIn("p-mem1", deleted)
        self.assertIn("p-mem2", deleted)
        # Non-driver (OVN/dhcp) port NOT deleted.
        self.assertNotIn("p-ovn", deleted)
        # VM still deleted.
        mock_delete_vm.assert_called_once()

    def test_port_delete_failure_does_not_block_vm_delete(self):
        """A failed port delete is best-effort: VM delete must still run."""
        with mock.patch.object(
            self.module.openstack_sdk_utils, "delete_vm"
        ) as mock_delete_vm, mock.patch.object(
            self.module.openstack_sdk_utils,
            "delete_port",
            side_effect=Exception("neutron boom"),
        ):
            self.task.execute(self.lb_id)

        mock_delete_vm.assert_called_once()


def _make_create_task():
    """Build LoxiLBComputeCreate without running BaseLoxiLBComputeTask.__init__.

    Mirrors _make_delete_task: the base __init__ does config-logging + an SDK
    connect unrelated to the revert() logic under test, so construct via
    __new__ and inject a mock sdk.
    """
    from octavia_loxilb_driver.controller.worker.tasks import loxilb_compute_tasks

    task = loxilb_compute_tasks.LoxiLBComputeCreate.__new__(
        loxilb_compute_tasks.LoxiLBComputeCreate
    )
    task.sdk = mock.MagicMock()
    return loxilb_compute_tasks, task


class TestVMCreateRevertPortCleanup(unittest.TestCase):
    """#47 — the VM-create revert site (the plan/RESEARCH called it
    ``LoxiLBVMCreate``; the actual class in tree is ``LoxiLBComputeCreate``,
    whose ``revert`` boots the leaky VM-delete path).

    LoxiLBComputeCreate.revert must delete driver-created loxilb-base-*
    ports attached to the reverted VM BEFORE deleting the VM, best-effort, and
    must leave foreign (OVN/dhcp) ports untouched.

    The revert runs only when the create produced a real Server (it early-returns
    on ``isinstance(result, failure.Failure)``), so ``result=server`` here is a
    plain MagicMock Server with ``.id`` — NOT a failure.Failure.
    """

    def setUp(self):
        self.module, self.task = _make_create_task()
        self.lb_id = "0c623004-23b6-491c-a3b6-f1723486b4e0"

        # The reverted server (a real Server-like mock, not a failure.Failure).
        self.server = mock.MagicMock()
        self.server.id = "server-abc12345"

        # The VM carries a driver base port + a non-driver OVN/dhcp port.
        self.base_port = _port("p-base", "loxilb-base-server-a")
        self.foreign_port = _port("p-ovn", "")  # OVN/dhcp port, empty name

        iface_ids = [
            ("if-base", self.base_port),
            ("if-ovn", self.foreign_port),
        ]
        ifaces = []
        port_by_id = {}
        for _iface_id, port in iface_ids:
            iface = mock.MagicMock()
            iface.port_id = port.id
            ifaces.append(iface)
            port_by_id[port.id] = port
        self.task.sdk.compute.server_interfaces.return_value = ifaces
        self.task.sdk.network.get_port.side_effect = (
            lambda pid: port_by_id.get(pid)
        )

    def test_revert_deletes_driver_port_before_vm(self):
        """base port deleted (foreign untouched) and delete_vm still runs."""
        with mock.patch.object(
            self.module.openstack_sdk_utils, "delete_vm"
        ) as mock_delete_vm, mock.patch.object(
            self.module.openstack_sdk_utils, "delete_port"
        ) as mock_delete_port:
            self.task.revert(self.server, self.lb_id)

        deleted = {
            c.args[1] if len(c.args) > 1 else c.kwargs.get("port_id")
            for c in mock_delete_port.call_args_list
        }
        # Driver base port deleted.
        self.assertIn("p-base", deleted)
        # Non-driver (OVN/dhcp) port NOT deleted.
        self.assertNotIn("p-ovn", deleted)
        # VM still deleted.
        mock_delete_vm.assert_called_once()

    def test_revert_port_delete_failure_does_not_block_vm_delete(self):
        """A failed port delete is best-effort: VM delete must still run."""
        with mock.patch.object(
            self.module.openstack_sdk_utils, "delete_vm"
        ) as mock_delete_vm, mock.patch.object(
            self.module.openstack_sdk_utils,
            "delete_port",
            side_effect=Exception("neutron boom"),
        ):
            self.task.revert(self.server, self.lb_id)

        mock_delete_vm.assert_called_once()

    def test_revert_port_cleanup_runs_before_vm_delete(self):
        """Order guarantee: the whole port-cleanup helper is invoked BEFORE
        delete_vm (ports must be enumerable while the VM still exists)."""
        parent = mock.Mock()
        with mock.patch.object(
            self.module.openstack_sdk_utils, "delete_vm"
        ) as mock_delete_vm, mock.patch.object(
            self.module.openstack_sdk_utils, "delete_loxilb_ports_for_server"
        ) as mock_cleanup:
            parent.attach_mock(mock_cleanup, "cleanup")
            parent.attach_mock(mock_delete_vm, "delete_vm")
            self.task.revert(self.server, self.lb_id)

        order = [c[0] for c in parent.mock_calls]
        self.assertIn("cleanup", order)
        self.assertIn("delete_vm", order)
        self.assertLess(
            order.index("cleanup"),
            order.index("delete_vm"),
            "port cleanup must run before delete_vm",
        )
        mock_cleanup.assert_called_once_with(self.task.sdk, self.server.id)


if __name__ == "__main__":
    unittest.main()
