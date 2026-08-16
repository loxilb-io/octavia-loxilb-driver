"""Unit tests for LoxiLBPlugVIPPort in-guest VIP-NIC plumbing (#36 cross-subnet).

Under amphora_style/l2_aap with the VIP on one subnet and members on a
different (router-joined) subnet, ``LoxiLBPlugVIPPort`` attaches a VIP-subnet
NIC to the loxilb VM via ``plug_aap_port`` but historically did NOT configure
that NIC in-guest. The in-guest VIP/route config (#36-II/IV) only ran on the
member-subnet attach (``controller_worker.create_member``) behind a "VIP in this
subnet" guard that is FALSE cross-subnet — so the VIP was never plumbed onto the
VIP-subnet NIC, no default route was set via the VIP gateway, and
FIP->VIP->backend traffic failed.

These tests assert that ``LoxiLBPlugVIPPort.execute`` plumbs the VIP-subnet NIC
in-guest after the AAP attach: base IP + VIP/32 + default route via the VIP
subnet gateway, keyed on the plugged base port's MAC, using the loxilb mgmt IP.
"""

import contextlib
import unittest
from unittest import mock


def _make_task():
    """Build LoxiLBPlugVIPPort without running BaseLoxiLBNetworkTask.__init__.

    The base __init__ does I/O (config logging + SDK connect) unrelated to the
    execute() logic under test, so we construct via __new__ and inject a mock
    sdk connection.
    """
    from octavia_loxilb_driver.controller.worker.tasks import loxilb_network_tasks

    task = loxilb_network_tasks.LoxiLBPlugVIPPort.__new__(
        loxilb_network_tasks.LoxiLBPlugVIPPort
    )
    task.sdk = mock.MagicMock()
    return loxilb_network_tasks, task


class TestPlugVIPPortInGuest(unittest.TestCase):
    def setUp(self):
        self.module, self.task = _make_task()

        # Ensure CONF.loxilb (incl. default_topology) is registered so the
        # cloud-wide-fallback path is exercisable via mock.patch.object below.
        from octavia_loxilb_driver.common import config as loxilb_config

        loxilb_config.register_opts(self.module.CONF)

        # loxilb server with a resolvable mgmt IP
        self.server = mock.MagicMock()
        self.server.id = "server-abc"

        # VIP port: VIP 10.1.1.50 on vip_subnet (router-joined to member subnet)
        self.vip_port = mock.MagicMock()
        self.vip_port.id = "vipport-1"
        self.vip_port.network_id = "vipnet-1"
        self.vip_port.fixed_ips = [{"ip_address": "10.1.1.50"}]
        self.vip_subnet_id = "vipsubnet-1"

        # amp_data returned by plug_aap_port (base port carries the VIP NIC)
        self.amp_data = {
            "id": "baseport-1",
            "network_id": "vipnet-1",
            "fixed_ips": [{"ip_address": "10.1.1.7", "subnet_id": "vipsubnet-1"}],
            "allowed_address_pairs": [{"ip_address": "10.1.1.50"}],
            "vip_ip": "10.1.1.50",
            "vip_port_id": "vipport-1",
            "base_port_id": "baseport-1",
        }

        # base port object the task fetches by base_port_id for MAC-keyed config
        self.base_port = mock.MagicMock()
        self.base_port.id = "baseport-1"
        self.base_port.mac_address = "fa:16:3e:aa:bb:cc"
        self.base_port.fixed_ips = [{"ip_address": "10.1.1.7"}]
        self.task.sdk.network.get_port.return_value = self.base_port

        # VIP subnet object: CIDR + gateway (the client-return default route)
        self.vip_subnet = mock.MagicMock()
        self.vip_subnet.id = "vipsubnet-1"
        self.vip_subnet.cidr = "10.1.1.0/24"
        self.vip_subnet.gateway_ip = "10.1.1.1"
        self.task.sdk.network.get_subnet.return_value = self.vip_subnet

    def _run(self, loadbalancer_topology=None, default_topology=None):
        """Run execute() under mocked SDK + loxilb config.

        ``loadbalancer_topology`` is forwarded to execute() as the optional
        per-LB topology (None == not supplied, the non-strategy flow case).
        ``default_topology`` (when given) patches CONF.loxilb.default_topology
        for the duration of the call to exercise the cloud-wide fallback.
        """
        patches = [
            mock.patch.object(
                self.module.openstack_sdk_utils,
                "plug_aap_port",
                return_value=self.amp_data,
            ),
            mock.patch.object(
                self.module.openstack_sdk_utils,
                "get_server_ip",
                return_value="192.168.99.7",
            ),
            mock.patch(
                "octavia_loxilb_driver.common.loxilb_network_config."
                "configure_loxilb_interface",
                return_value=True,
            ),
        ]
        if default_topology is not None:
            patches.append(
                mock.patch.object(
                    self.module.CONF.loxilb,
                    "default_topology",
                    default_topology,
                )
            )
        with contextlib.ExitStack() as stack:
            mocks = [stack.enter_context(p) for p in patches]
            m_cfg = mocks[2]
            kwargs = {}
            if loadbalancer_topology is not None:
                kwargs["loadbalancer_topology"] = loadbalancer_topology
            result = self.task.execute(
                self.server, self.vip_port, self.vip_subnet_id, **kwargs
            )
        return result, m_cfg

    def test_configures_vip_nic_inguest_with_vip_and_route(self):
        """execute() must plumb the VIP-subnet NIC in-guest after the AAP attach."""
        result, m_cfg = self._run()

        # AAP result still propagates downstream
        self.assertEqual(result, self.amp_data)

        # in-guest config MUST be invoked exactly once for the VIP NIC
        self.assertTrue(
            m_cfg.called,
            "LoxiLBPlugVIPPort.execute did not configure the VIP-subnet NIC in-guest "
            "(missing configure_loxilb_interface call) — cross-subnet VIP plumbing gap",
        )
        _, kwargs = m_cfg.call_args

        # uses the loxilb mgmt IP
        self.assertEqual(kwargs.get("loxilb_ip"), "192.168.99.7")
        # targets the plugged base port (MAC-keyed in-guest NIC lookup)
        self.assertIs(kwargs.get("openstack_port"), self.base_port)
        # assigns the VIP as /32 on this NIC
        self.assertEqual(kwargs.get("vip_address"), "10.1.1.50")
        # default route via the VIP subnet gateway (client-return path, H2)
        self.assertEqual(kwargs.get("gateway_ip"), "10.1.1.1")

    def test_inguest_failure_does_not_break_aap_result(self):
        """A best-effort in-guest config failure must not fail the task."""
        with mock.patch.object(
            self.module.openstack_sdk_utils, "plug_aap_port", return_value=self.amp_data
        ), mock.patch.object(
            self.module.openstack_sdk_utils,
            "get_server_ip",
            return_value="192.168.99.7",
        ), mock.patch(
            "octavia_loxilb_driver.common.loxilb_network_config.configure_loxilb_interface",
            side_effect=Exception("loxilb api down"),
        ):
            result = self.task.execute(self.server, self.vip_port, self.vip_subnet_id)
        self.assertEqual(result, self.amp_data)

    def test_single_per_lb_pins_vip_even_when_conf_default_is_as(self):
        """REGRESSION: a per-LB SINGLE LB pins the VIP/32 on its data NIC even
        when the cloud-wide CONF.loxilb.default_topology is ACTIVE_STANDBY.

        Against the pre-fix code (which read CONF.loxilb.default_topology and
        ignored the per-LB topology) this FAILS: the SINGLE LB inherited the
        cloud A/S default, set vip_for_inguest=None, and deferred to the A/S
        master-only hook that never runs for a single node -> VIP never pinned,
        OVN could not ARP-resolve it, client->VIP traffic black-holed.
        """
        _, m_cfg = self._run(
            loadbalancer_topology="SINGLE",
            default_topology="ACTIVE_STANDBY",
        )
        self.assertTrue(m_cfg.called)
        _, kwargs = m_cfg.call_args
        # SINGLE per-LB topology MUST pin the VIP/32 despite the A/S cloud default
        self.assertEqual(kwargs.get("vip_address"), "10.1.1.50")

    def test_as_per_lb_defers_vip_pin(self):
        """A per-LB ACTIVE_STANDBY LB still defers the VIP/32 pin to the
        master-only strategy hook (vip_address=None). A/S behavior unchanged."""
        _, m_cfg = self._run(loadbalancer_topology="ACTIVE_STANDBY")
        self.assertTrue(m_cfg.called)
        _, kwargs = m_cfg.call_args
        self.assertIsNone(kwargs.get("vip_address"))

    def test_topology_resolution_degrades_to_conf_default(self):
        """With NO per-LB topology passed (the non-strategy flow case), the
        gate degrades to CONF.loxilb.default_topology and never raises. Here
        the cloud default is SINGLE, so the VIP/32 is pinned."""
        _, m_cfg = self._run(default_topology="SINGLE")
        self.assertTrue(m_cfg.called)
        _, kwargs = m_cfg.call_args
        self.assertEqual(kwargs.get("vip_address"), "10.1.1.50")


if __name__ == "__main__":
    unittest.main()
