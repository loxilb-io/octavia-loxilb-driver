"""Unit tests for listener-port security-group management (#41).

Root cause (live c5.metal 2026-06-02): in amphora_style/l2_aap the loxilb VM's
VIP-NIC port carries the default lb-mgmt security group, which only admits
SSH(22) + ICMP. When a listener is created the driver programs the loxilb
service rule but never opens a matching Neutron ingress rule for the listener
protocol+port, so inbound client -> VIP:<listener_port> is dropped by the SG
(FIP->VIP:81 = HTTP 000). Manually adding ingress TCP 81 made it HTTP 200.

The fix adds Neutron SG-rule helpers to ``openstack_sdk_utils`` and wires them
into listener create/delete:

  * ``find_loxilb_vip_nic_sg_ids`` — resolve the SG(s) on the loxilb VM's
    VIP-network NIC (the base port created by ``plug_aap_port``).
  * ``ensure_listener_security_group_rule`` — idempotently add an ingress rule
    for the listener protocol+port (no duplicate / no error if it exists).
  * ``remove_listener_security_group_rule`` — remove that ingress rule on
    listener delete (best-effort; tolerates already-gone).

These tests exercise the helpers with a mocked OpenStack connection.
"""

import unittest
from unittest import mock

from octavia_loxilb_driver.common import openstack_sdk_utils as sdk


def _rule(rid, direction="ingress", protocol="tcp", pmin=81, pmax=81,
          ethertype="IPv4"):
    r = mock.MagicMock()
    r.id = rid
    r.direction = direction
    r.protocol = protocol
    r.port_range_min = pmin
    r.port_range_max = pmax
    r.ether_type = ethertype
    return r


class TestFindVipNicSecurityGroups(unittest.TestCase):
    def test_resolves_sg_from_vip_network_base_port(self):
        """Returns the SG ids on the loxilb VM's VIP-network NIC port."""
        conn = mock.MagicMock()
        server = mock.MagicMock()
        server.id = "srv-1"

        iface = mock.MagicMock()
        iface.port_id = "port-vip"
        conn.compute.server_interfaces.return_value = [iface]

        port = mock.MagicMock()
        port.network_id = "vip-net"
        port.security_group_ids = ["sg-1"]
        conn.network.get_port.return_value = port

        sg_ids = sdk.find_loxilb_vip_nic_sg_ids(conn, server, "vip-net")

        self.assertEqual(sg_ids, ["sg-1"])

    def test_returns_empty_when_no_matching_nic(self):
        conn = mock.MagicMock()
        server = mock.MagicMock()
        server.id = "srv-1"
        iface = mock.MagicMock()
        iface.port_id = "port-x"
        conn.compute.server_interfaces.return_value = [iface]
        port = mock.MagicMock()
        port.network_id = "other-net"
        port.security_group_ids = ["sg-9"]
        conn.network.get_port.return_value = port

        sg_ids = sdk.find_loxilb_vip_nic_sg_ids(conn, server, "vip-net")
        self.assertEqual(sg_ids, [])


class TestEnsureListenerSecurityGroupRule(unittest.TestCase):
    def test_creates_rule_when_absent(self):
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = []

        sdk.ensure_listener_security_group_rule(conn, "sg-1", "TCP", 81)

        conn.network.create_security_group_rule.assert_called_once()
        kwargs = conn.network.create_security_group_rule.call_args.kwargs
        self.assertEqual(kwargs["security_group_id"], "sg-1")
        self.assertEqual(kwargs["direction"], "ingress")
        self.assertEqual(kwargs["protocol"], "tcp")
        self.assertEqual(kwargs["port_range_min"], 81)
        self.assertEqual(kwargs["port_range_max"], 81)

    def test_idempotent_when_rule_exists(self):
        """Must NOT create a duplicate rule if a matching one already exists."""
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = [_rule("r-1")]

        sdk.ensure_listener_security_group_rule(conn, "sg-1", "tcp", 81)

        conn.network.create_security_group_rule.assert_not_called()

    def test_swallows_conflict_on_concurrent_create(self):
        """A 409/Conflict from a racing create must not propagate (idempotent)."""
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = []
        conn.network.create_security_group_rule.side_effect = (
            openstack_conflict()
        )

        # Should not raise.
        sdk.ensure_listener_security_group_rule(conn, "sg-1", "tcp", 81)

    def test_maps_udp_protocol(self):
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = []
        sdk.ensure_listener_security_group_rule(conn, "sg-1", "UDP", 53)
        kwargs = conn.network.create_security_group_rule.call_args.kwargs
        self.assertEqual(kwargs["protocol"], "udp")


class TestRemoveListenerSecurityGroupRule(unittest.TestCase):
    def test_removes_matching_rule(self):
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = [_rule("r-1")]

        sdk.remove_listener_security_group_rule(conn, "sg-1", "tcp", 81)

        conn.network.delete_security_group_rule.assert_called_once_with("r-1")

    def test_noop_when_rule_absent(self):
        conn = mock.MagicMock()
        conn.network.security_group_rules.return_value = []
        sdk.remove_listener_security_group_rule(conn, "sg-1", "tcp", 81)
        conn.network.delete_security_group_rule.assert_not_called()


class TestCountPortsUsingSg(unittest.TestCase):
    def test_counts_ports_with_filter(self):
        conn = mock.MagicMock()
        conn.network.ports.return_value = [mock.MagicMock(), mock.MagicMock()]
        self.assertEqual(sdk.count_ports_using_sg(conn, "sg-1"), 2)

    def test_zero_on_failure_is_safe(self):
        conn = mock.MagicMock()
        conn.network.ports.side_effect = RuntimeError("boom")
        # 0 -> caller treats as "do not remove" (safe).
        self.assertEqual(sdk.count_ports_using_sg(conn, "sg-1"), 0)


def openstack_conflict():
    """Build a ConflictException-like error for the racing-create test."""
    try:
        from openstack import exceptions as os_exc

        return os_exc.ConflictException("duplicate rule")
    except Exception:
        return Exception("Conflict")


if __name__ == "__main__":
    unittest.main()
