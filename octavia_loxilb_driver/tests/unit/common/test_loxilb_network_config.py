"""Unit tests for LoxiLBNetworkConfigurator VIP + default-route plumbing (bug #36 II/IV).

These cover the amphora_style dataplane fixes: assigning the LB VIP to the
loxilb data NIC (so the guest ARP-responds for it) and programming a default
route (so fullnat/snat return traffic reaches off-subnet clients). Both were
live-verified to be the missing pieces that unblocked end-to-end traffic.
"""

import unittest
from unittest import mock

from octavia_loxilb_driver.common import loxilb_network_config


class _Resp:
    def __init__(self, status_code=200, text="ok"):
        self.status_code = status_code
        self.text = text


class TestLoxiLBVipAndRoute(unittest.TestCase):
    def setUp(self):
        self.cfg = loxilb_network_config.LoxiLBNetworkConfigurator("10.0.0.5", api_port=11111)

    @mock.patch.object(loxilb_network_config.requests, "post", return_value=_Resp(200))
    def test_configure_vip_posts_slash32(self, m_post):
        """#36(II): configure_vip POSTs the VIP as a /32 on the interface."""
        ok = self.cfg.configure_vip("ens7", "10.2.1.217")
        self.assertTrue(ok)
        _, kwargs = m_post.call_args
        self.assertEqual(kwargs["json"], {"dev": "ens7", "ipAddress": "10.2.1.217/32"})

    @mock.patch.object(loxilb_network_config.requests, "post", return_value=_Resp(200))
    def test_configure_default_route_payload(self, m_post):
        """#36(IV): configure_default_route POSTs a 0.0.0.0/0 route via the gateway."""
        ok = self.cfg.configure_default_route("10.2.1.1")
        self.assertTrue(ok)
        args, kwargs = m_post.call_args
        self.assertTrue(args[0].endswith("/config/route"))
        self.assertEqual(
            kwargs["json"], {"destinationIPNet": "0.0.0.0/0", "gateway": "10.2.1.1"}
        )

    @mock.patch.object(loxilb_network_config.requests, "post", return_value=_Resp(409, "exists"))
    def test_configure_default_route_existing_is_benign(self, m_post):
        """#36(IV): a non-200 (route already exists) returns False, not an exception."""
        self.assertFalse(self.cfg.configure_default_route("10.2.1.1"))

    def test_configure_interface_plumbs_vip_and_route(self):
        """#36(II)/(IV): configure_interface_from_port also assigns VIP + route when given."""
        self.cfg.wait_for_interface_discovery = mock.Mock(return_value="ens7")
        self.cfg.configure_ip_address = mock.Mock(return_value=True)
        self.cfg.configure_vip = mock.Mock(return_value=True)
        self.cfg.configure_default_route = mock.Mock(return_value=True)

        port = mock.Mock()
        port.mac_address = "fa:16:3e:aa:bb:cc"
        port.id = "port-1"
        port.fixed_ips = [{"ip_address": "10.2.1.224"}]
        subnet = mock.Mock()
        subnet.cidr = "10.2.1.0/24"

        ok = self.cfg.configure_interface_from_port(
            port, subnet, vip_address="10.2.1.217", gateway_ip="10.2.1.1"
        )
        self.assertTrue(ok)
        self.cfg.configure_ip_address.assert_called_once_with("ens7", "10.2.1.224", "24")
        self.cfg.configure_vip.assert_called_once_with("ens7", "10.2.1.217")
        self.cfg.configure_default_route.assert_called_once_with("10.2.1.1")

    def test_configure_interface_without_vip_skips_plumbing(self):
        """No vip/gateway -> only the base IP is configured (back-compat)."""
        self.cfg.wait_for_interface_discovery = mock.Mock(return_value="ens7")
        self.cfg.configure_ip_address = mock.Mock(return_value=True)
        self.cfg.configure_vip = mock.Mock(return_value=True)
        self.cfg.configure_default_route = mock.Mock(return_value=True)

        port = mock.Mock()
        port.mac_address = "fa:16:3e:aa:bb:cc"
        port.id = "port-1"
        port.fixed_ips = [{"ip_address": "10.2.1.224"}]
        subnet = mock.Mock()
        subnet.cidr = "10.2.1.0/24"

        ok = self.cfg.configure_interface_from_port(port, subnet)
        self.assertTrue(ok)
        self.cfg.configure_vip.assert_not_called()
        self.cfg.configure_default_route.assert_not_called()


if __name__ == "__main__":
    unittest.main()
