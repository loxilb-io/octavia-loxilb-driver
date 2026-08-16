"""Unit tests for node-parameterized LoxiLBComputeCreate (09-03 Task 2).

LoxiLBComputeCreate is extended so the 09-04 pair_bootstrap can call it twice
(one per A/S node) with a per-node index, per-node cloud-init ``user_data``
(from common/ha_config), and ``scheduler_hints={"group": <sg_id>}`` from the
anti-affinity server group created in 09-03. These tests assert the three new
parameters are threaded into ``openstack_sdk_utils.create_vm``, and that the
existing SINGLE path (no extra params) still calls create_vm with the
lb-id-resolvable name and no HA kwargs.
"""
import unittest
from unittest import mock


def _make_create_task():
    """Build LoxiLBComputeCreate without running BaseLoxiLBComputeTask.__init__.

    The base __init__ does I/O (config logging + SDK connect); construct via
    __new__ and inject a mock sdk, mirroring test_compute_delete_port_cleanup.
    """
    from octavia_loxilb_driver.controller.worker.tasks import (
        loxilb_compute_tasks,
    )

    task = loxilb_compute_tasks.LoxiLBComputeCreate.__new__(
        loxilb_compute_tasks.LoxiLBComputeCreate
    )
    task.sdk = mock.MagicMock()
    # vip_subnet resolution -> network_id
    subnet = mock.MagicMock()
    subnet.network_id = "vip-net-1"
    task.sdk.network.get_subnet.return_value = subnet
    return loxilb_compute_tasks, task


class TestLoxiLBComputeCreateNodeParams(unittest.TestCase):
    def setUp(self):
        self.module, self.task = _make_create_task()
        self.lb_id = "0c623004-23b6-491c-a3b6-f1723486b4e0"
        # Keep CONF.loxilb attribute reads simple/deterministic.
        self.conf_patch = mock.patch.object(
            self.module, "CONF"
        )
        self.mock_conf = self.conf_patch.start()
        self.mock_conf.loxilb.security_group_ids = ["sg-a"]
        self.mock_conf.loxilb.key_name = ""
        self.mock_conf.loxilb.use_mgmt_network = True
        self.mock_conf.loxilb.mgmt_network_id = "mgmt-net-1"

    def tearDown(self):
        self.conf_patch.stop()

    def _run(self, **extra):
        srv = mock.MagicMock()
        srv.id = "srv-1"
        with mock.patch.object(
            self.module.openstack_sdk_utils, "create_vm", return_value=srv
        ) as mock_create_vm:
            self.task.execute(
                self.lb_id,
                image_tag="tag",
                flavor_name="flv",
                vip_subnet_id="vip-subnet-1",
                **extra,
            )
        _, kwargs = mock_create_vm.call_args
        return kwargs

    def test_node_params_threaded_into_create_vm(self):
        kwargs = self._run(
            idx=1,
            user_data="#cloud-config\n# node-1\n",
            scheduler_hints={"group": "sg-grp-1"},
        )
        self.assertEqual(kwargs["user_data"], "#cloud-config\n# node-1\n")
        self.assertEqual(kwargs["scheduler_hints"], {"group": "sg-grp-1"})

    def test_name_still_lb_id_resolvable(self):
        """The VM name must remain matchable by the lb-id matcher."""
        from octavia_loxilb_driver.common import openstack_sdk_utils

        kwargs = self._run(idx=0)
        name = kwargs["name"]
        # The bare-lb-id matcher must resolve this VM back to its lb_id.
        conn = mock.MagicMock()
        srv = mock.MagicMock()
        srv.name = name
        conn.compute.servers.return_value = [srv]
        self.assertIn(
            self.lb_id,
            openstack_sdk_utils.list_loxilb_server_lb_ids(conn),
        )

    def test_single_path_no_ha_kwargs(self):
        """Backward-compat: no node params => no HA kwargs to create_vm."""
        kwargs = self._run()
        self.assertIsNone(kwargs.get("user_data"))
        self.assertIsNone(kwargs.get("scheduler_hints"))

    def test_availability_zone_threaded_into_create_vm(self):
        """CR-02: availability_zone from the flow store reaches create_vm."""
        kwargs = self._run(idx=1, availability_zone="az-2")
        self.assertEqual(kwargs["availability_zone"], "az-2")

    def test_availability_zone_blank_passes_none(self):
        """CR-02: an empty AZ collapses to None (create_vm leaves AZ unset)."""
        kwargs = self._run(idx=0, availability_zone="")
        self.assertIsNone(kwargs["availability_zone"])

    def test_self_idx_stamped_into_vm_metadata(self):
        """CR-03: the BFD --self index is stamped into Nova server metadata so
        failover_pair can delete the dead node by identity (not list position)."""
        from octavia_loxilb_driver.common import openstack_sdk_utils

        kwargs = self._run(idx=1)
        meta = kwargs["metadata"]
        self.assertEqual(
            meta[openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY], "1"
        )

    def test_no_ssh_key_passes_none_not_hardcoded_name(self):
        """CR-05: with no key_name configured, create_vm gets key_name=None.

        The prior code substituted a hardcoded "octavia_ssh_key", which either
        broke create (KeypairNotFound) or injected an unintended key.
        """
        self.mock_conf.loxilb.key_name = ""
        kwargs = self._run(idx=0)
        self.assertIsNone(kwargs["key_name"])
        self.assertNotEqual(kwargs["key_name"], "octavia_ssh_key")


if __name__ == "__main__":
    unittest.main()
