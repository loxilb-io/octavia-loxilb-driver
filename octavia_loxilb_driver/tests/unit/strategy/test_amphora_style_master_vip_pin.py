"""Master-only VIP pin for amphora_style A/S (debug: as-vip-arp-master-only-pin).

Root cause (proven live, LB 52582fa7): the driver pins the VIP/32 on ``ens7`` of
BOTH A/S nodes, so OVN non-deterministically ARP-resolves the VIP to ONE node
(observed: the BACKUP) and the VIP black-holes BEFORE any failover. loxilb's
native HA adds the VIP only to ``lo`` + one-shot GARP and passes ARP to the
kernel, so under OVN the VIP must sit on EXACTLY ONE node's ``ens7`` kernel
address — the elected MASTER — and MOVE on failover.

Fix design A (single-owner static pin):
  * ``pair_bootstrap`` (after BFD election): pin VIP/32 on the cistate-MASTER's
    ``ens7`` ONLY; ensure it is ABSENT on the BACKUP.
  * ``failover_pair`` / heartbeat role hook (on role change): ADD VIP/32 to the
    NEW master and REMOVE it from the other node.
  * SINGLE / l2_aap single-node behaviour UNCHANGED.

These tests assert the strategy-level contract of the new
``_pin_vip_on_master`` helper. They are RED until the fix lands.

This module imports the same sys.modules base_taskflow / octavia stubs the main
suite installs (test_amphora_style is imported first to register them).
"""
import unittest
from unittest.mock import MagicMock, patch

# Importing the sibling suite installs the octavia.* / base_taskflow sys.modules
# stubs that AmphoraStyleStrategy needs to import on a deps-light env.
import octavia_loxilb_driver.tests.unit.strategy.test_amphora_style  # noqa: F401


class TestAmphoraStyleMasterOnlyVIPPin(unittest.TestCase):
    """Design A — VIP/32 lives on the MASTER's ens7 ONLY, moved on failover."""

    DATA_IFACE = "ens7"
    VIP = "10.0.0.7"

    def _make_strategy(self):
        from octavia_loxilb_driver.strategy.amphora_style import (
            AmphoraStyleStrategy,
        )

        sub_driver_patches = [
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.loadbalancer_driver"
            ),
            patch("octavia_loxilb_driver.strategy.amphora_style.listener_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.pool_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.member_driver"),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.healthmonitor_driver"
            ),
        ]
        for p in sub_driver_patches:
            p.start()
            self.addCleanup(p.stop)

        config = MagicMock()
        config.api_use_ssl = False
        config.api_port = 11111
        config.mgmt_network_id = "lb-mgmt-net"
        config.bfd_peer_network = "mgmt"
        return AmphoraStyleStrategy(
            api_client=MagicMock(),
            resource_mapper=MagicMock(),
            config=config,
        )

    def _intent(self, lb_id="lb-vip", vip="10.0.0.7"):
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_address = vip
        intent.vip_subnet_id = "subnet-vip"
        return intent

    def _patch_configurators(self):
        """Patch LoxiLBNetworkConfigurator -> a distinct mock per loxilb_ip.

        Returns the {mgmt_ip: mock_configurator} registry so tests can assert
        which node got configure_vip (POST /32) vs remove_ip_address (DELETE).
        """
        configurators = {}

        def _factory(loxilb_ip, api_port=11111, *a, **kw):
            configurators.setdefault(loxilb_ip, MagicMock(name=f"cfg-{loxilb_ip}"))
            return configurators[loxilb_ip]

        p = patch(
            "octavia_loxilb_driver.common.loxilb_network_config."
            "LoxiLBNetworkConfigurator",
            side_effect=_factory,
        )
        p.start()
        self.addCleanup(p.stop)
        return configurators

    def _patch_node_roles(self, strategy, roles):
        """Patch _resolve_pair_node_ips + cistate so node mgmt IPs map to roles.

        ``roles`` is ``{mgmt_ip: "MASTER"|"BACKUP"}``. Each node's single-target
        client returns that role from cistate.
        """
        nodes = [
            {"server": MagicMock(name=ip), "api_ip": ip, "peer_ip": ip}
            for ip in roles
        ]
        p_nodes = patch.object(
            strategy, "_resolve_pair_node_ips", return_value=nodes
        )
        p_nodes.start()
        self.addCleanup(p_nodes.stop)

        clients = {}

        def _client_factory(api_ip):
            c = MagicMock(name=f"client-{api_ip}")
            c.get_cistate.return_value = [
                {"instance": "llb-inst0", "state": roles[api_ip], "vip": "0.0.0.0"}
            ]
            clients[api_ip] = c
            return c

        p_client = patch.object(
            strategy, "_single_target_client", side_effect=_client_factory
        )
        p_client.start()
        self.addCleanup(p_client.stop)
        return clients

    # ------------------------------------------------------------------
    # (a) bootstrap: VIP on MASTER's ens7 ONLY, removed from BACKUP.
    # ------------------------------------------------------------------

    def test_pin_vip_on_master_pins_master_only_master_is_node1(self):
        """MASTER node .247 (idx-non-deterministic) gets the VIP; .193 BACKUP
        has it REMOVED. Election is driven by cistate, NOT node index."""
        strategy = self._make_strategy()
        intent = self._intent(vip=self.VIP)
        # .193 is listed FIRST but is the BACKUP; .247 is the MASTER.
        configurators = self._patch_configurators()
        self._patch_node_roles(
            strategy, {"192.168.0.193": "BACKUP", "192.168.0.247": "MASTER"}
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ):
            strategy._pin_vip_on_master(MagicMock(), intent.id, intent)

        master = configurators["192.168.0.247"]
        backup = configurators["192.168.0.193"]
        # MASTER: VIP/32 POSTed on ens7.
        master.configure_vip.assert_called_once_with(self.DATA_IFACE, self.VIP)
        # MASTER: VIP must NOT be removed from the master.
        self.assertFalse(
            any(
                self.VIP in str(c)
                for c in master.remove_ip_address.call_args_list
            ),
            "VIP must not be removed from the MASTER",
        )
        # BACKUP: VIP/32 REMOVED from ens7; never POSTed on the backup.
        backup.remove_ip_address.assert_called_once_with(
            self.DATA_IFACE, self.VIP, "32"
        )
        backup.configure_vip.assert_not_called()

    def test_pin_vip_on_master_pins_master_only_master_is_node0(self):
        """Symmetric: when the FIRST-listed node is MASTER, it gets the VIP and
        the second is cleaned — proves the choice is cistate-driven, not order."""
        strategy = self._make_strategy()
        intent = self._intent(vip=self.VIP)
        configurators = self._patch_configurators()
        self._patch_node_roles(
            strategy, {"192.168.0.193": "MASTER", "192.168.0.247": "BACKUP"}
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ):
            strategy._pin_vip_on_master(MagicMock(), intent.id, intent)

        configurators["192.168.0.193"].configure_vip.assert_called_once_with(
            self.DATA_IFACE, self.VIP
        )
        configurators["192.168.0.247"].configure_vip.assert_not_called()
        configurators["192.168.0.247"].remove_ip_address.assert_called_once_with(
            self.DATA_IFACE, self.VIP, "32"
        )

    def test_pin_vip_never_pins_on_both_nodes(self):
        """REGRESSION for the bug: configure_vip must be called on EXACTLY ONE
        node (the old code pinned the VIP on BOTH ens7 -> ARP black hole)."""
        strategy = self._make_strategy()
        intent = self._intent(vip=self.VIP)
        configurators = self._patch_configurators()
        self._patch_node_roles(
            strategy, {"192.168.0.193": "BACKUP", "192.168.0.247": "MASTER"}
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ):
            strategy._pin_vip_on_master(MagicMock(), intent.id, intent)

        pinned = [
            ip
            for ip, cfg in configurators.items()
            if cfg.configure_vip.call_count > 0
        ]
        self.assertEqual(
            len(pinned),
            1,
            f"VIP must be pinned on exactly ONE node, got {pinned}",
        )

    # ------------------------------------------------------------------
    # (b) failover / role change: VIP MOVES to the new master.
    # ------------------------------------------------------------------

    def test_pin_vip_moves_to_new_master_after_failover(self):
        """After failover the surviving node is MASTER: re-running the pin must
        ADD the VIP to the new master and REMOVE it from the other node."""
        strategy = self._make_strategy()
        intent = self._intent(vip=self.VIP)
        configurators = self._patch_configurators()
        # The OLD backup (.193) is now MASTER; the rebuilt node (.247) is BACKUP.
        self._patch_node_roles(
            strategy, {"192.168.0.193": "MASTER", "192.168.0.247": "BACKUP"}
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ):
            strategy._pin_vip_on_master(MagicMock(), intent.id, intent)

        configurators["192.168.0.193"].configure_vip.assert_called_once_with(
            self.DATA_IFACE, self.VIP
        )
        configurators["192.168.0.247"].remove_ip_address.assert_called_once_with(
            self.DATA_IFACE, self.VIP, "32"
        )

    def test_pin_vip_degrades_when_no_master(self):
        """Ambiguous cluster (no MASTER) must NOT crash and must NOT pin the VIP
        on a guessed node (mirrors the skip-rather-than-guess discipline)."""
        strategy = self._make_strategy()
        intent = self._intent(vip=self.VIP)
        configurators = self._patch_configurators()
        self._patch_node_roles(
            strategy, {"192.168.0.193": "BACKUP", "192.168.0.247": "BACKUP"}
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ):
            # Must not raise.
            strategy._pin_vip_on_master(MagicMock(), intent.id, intent)

        for cfg in configurators.values():
            cfg.configure_vip.assert_not_called()


if __name__ == "__main__":
    unittest.main()
