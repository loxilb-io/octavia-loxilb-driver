"""BFD-master verify + reboot-recovery for amphora_style A/S create (HA-AS-06).

Root cause (proven live 2026-06-25, lb=66387d0a): the OSS LoxiLB VM
intermittently DROPS a node's initial BFD POST on FIRST boot, so the in-guest
cluster never elects a MASTER — both nodes report NOT_DEFINED. The B3
``_pin_vip_on_master`` then correctly refuses to pin (skip-rather-than-guess)
and the VIP black-holes. A bare BFD re-POST does NOT recover it; a node REBOOT
(fresh boot) does. ``_ensure_bfd_master`` polls for a single MASTER and, when
absent, HARD-reboots BOTH nodes + re-POSTs BFD, bounded by
``[loxilb] bfd_master_reboot_attempts``.

Imports the sibling suite first to register the octavia.* / base_taskflow
sys.modules stubs AmphoraStyleStrategy needs on a deps-light env.
"""
import unittest
from unittest.mock import MagicMock, patch

import octavia_loxilb_driver.tests.unit.strategy.test_amphora_style  # noqa: F401


class TestAmphoraStyleBFDMasterRecovery(unittest.TestCase):
    def _make_strategy(self, attempts=2):
        from octavia_loxilb_driver.strategy.amphora_style import (
            AmphoraStyleStrategy,
        )

        for name in (
            "loadbalancer_driver",
            "listener_driver",
            "pool_driver",
            "member_driver",
            "healthmonitor_driver",
        ):
            p = patch(
                "octavia_loxilb_driver.strategy.amphora_style." + name
            )
            p.start()
            self.addCleanup(p.stop)

        config = MagicMock()
        config.api_use_ssl = False
        config.api_port = 11111
        config.mgmt_network_id = "lb-mgmt-net"
        config.bfd_peer_network = "mgmt"
        config.bfd_master_reboot_attempts = attempts
        config.vm_boot_timeout = 600
        return AmphoraStyleStrategy(
            api_client=MagicMock(),
            resource_mapper=MagicMock(),
            config=config,
        )

    def _intent(self, lb_id="lb-bfd"):
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_address = "10.0.0.9"
        intent.vip_subnet_id = "subnet-vip"
        return intent

    @staticmethod
    def _nodes():
        s0, s1 = MagicMock(), MagicMock()
        s0.id, s1.id = "srv-0", "srv-1"
        return [
            {"server": s0, "api_ip": "1.1.1.1", "peer_ip": "1.1.1.1"},
            {"server": s1, "api_ip": "2.2.2.2", "peer_ip": "2.2.2.2"},
        ]

    def _conn(self):
        conn = MagicMock()
        conn.compute.get_server.side_effect = lambda sid: MagicMock(id=sid)
        return conn

    def test_master_already_elected_no_reboot(self):
        svc = self._make_strategy()
        conn = self._conn()
        with patch.object(svc, "_resolve_pair_node_ips", return_value=self._nodes()), \
             patch.object(svc, "_node_cistate_role", side_effect=["MASTER", "BACKUP"]), \
             patch.object(svc, "_establish_bfd_peering") as peer:
            ok = svc._ensure_bfd_master(conn, "lb-bfd", self._intent())
        self.assertTrue(ok)
        conn.compute.reboot_server.assert_not_called()
        peer.assert_not_called()

    def test_reboot_recovers_master(self):
        svc = self._make_strategy(attempts=2)
        conn = self._conn()
        # round 1 (initial): both NOT_DEFINED -> no master; after one reboot,
        # round 2: a MASTER appears.
        roles = ["NOT_DEFINED", "NOT_DEFINED", "MASTER", "BACKUP"]
        with patch.object(svc, "_resolve_pair_node_ips", return_value=self._nodes()), \
             patch.object(svc, "_node_cistate_role", side_effect=roles), \
             patch.object(svc, "_establish_bfd_peering") as peer, \
             patch.object(svc, "_wait_bfd_up", return_value=True), \
             patch(
                 "octavia_loxilb_driver.strategy.amphora_style."
                 "openstack_sdk_utils.get_loxilb_server_ip",
                 return_value="1.1.1.1",
             ):
            ok = svc._ensure_bfd_master(conn, "lb-bfd", self._intent())
        self.assertTrue(ok)
        # exactly ONE reboot round -> both nodes rebooted once.
        self.assertEqual(conn.compute.reboot_server.call_count, 2)
        reboot_ids = {c.args[0] for c in conn.compute.reboot_server.call_args_list}
        self.assertEqual(reboot_ids, {"srv-0", "srv-1"})
        peer.assert_called_once()  # BFD re-POST after the reboot

    def test_degrades_after_exhausting_attempts(self):
        svc = self._make_strategy(attempts=2)
        conn = self._conn()
        with patch.object(svc, "_resolve_pair_node_ips", return_value=self._nodes()), \
             patch.object(svc, "_node_cistate_role", return_value="NOT_DEFINED"), \
             patch.object(svc, "_establish_bfd_peering"), \
             patch.object(svc, "_wait_bfd_up", return_value=False), \
             patch(
                 "octavia_loxilb_driver.strategy.amphora_style."
                 "openstack_sdk_utils.get_loxilb_server_ip",
                 return_value="1.1.1.1",
             ):
            ok = svc._ensure_bfd_master(conn, "lb-bfd", self._intent())
        self.assertFalse(ok)
        # 2 attempts x 2 nodes = 4 reboots, then degrade.
        self.assertEqual(conn.compute.reboot_server.call_count, 4)

    def test_attempts_zero_disables_recovery(self):
        svc = self._make_strategy(attempts=0)
        conn = self._conn()
        with patch.object(svc, "_resolve_pair_node_ips", return_value=self._nodes()), \
             patch.object(svc, "_node_cistate_role", return_value="NOT_DEFINED"), \
             patch.object(svc, "_establish_bfd_peering") as peer:
            ok = svc._ensure_bfd_master(conn, "lb-bfd", self._intent())
        self.assertFalse(ok)
        conn.compute.reboot_server.assert_not_called()
        peer.assert_not_called()

    def test_single_node_cannot_recover(self):
        """Only 1/2 nodes resolvable -> cannot reboot-recover, degrade."""
        svc = self._make_strategy(attempts=2)
        conn = self._conn()
        one = self._nodes()[:1]
        with patch.object(svc, "_resolve_pair_node_ips", return_value=one), \
             patch.object(svc, "_node_cistate_role", return_value="NOT_DEFINED"), \
             patch.object(svc, "_establish_bfd_peering"):
            ok = svc._ensure_bfd_master(conn, "lb-bfd", self._intent())
        self.assertFalse(ok)
        conn.compute.reboot_server.assert_not_called()


if __name__ == "__main__":
    unittest.main()
