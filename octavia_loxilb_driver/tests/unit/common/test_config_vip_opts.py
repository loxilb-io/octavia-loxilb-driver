"""Unit tests for Phase 4 Plan 01 new [loxilb] config opts.

Tests verify that the four new oslo.config options (vip_mode, vm_boot_timeout,
health_poll_interval, heartbeat_interval) are registered with correct defaults
and bounds.

Behaviors tested:
  - T1: CONF.loxilb.vip_mode default is 'l2_aap' after register_opts(CONF)
  - T2: CONF.loxilb.vip_mode = 'bgp' is accepted without error
  - T3: CONF.loxilb.vip_mode = 'invalid' raises oslo.config error
  - T4: CONF.loxilb.vm_boot_timeout default is 600, min 60, max 1800
  - T5: CONF.loxilb.health_poll_interval default is 5, min 1, max 30
  - T6: CONF.loxilb.heartbeat_interval default is 30, min 5, max 59
"""
import unittest

from oslo_config import cfg

from octavia_loxilb_driver.common.config import register_opts


def _fresh_conf():
    """Return a fresh oslo.config ConfigOpts with loxilb opts registered."""
    conf = cfg.ConfigOpts()
    register_opts(conf)
    return conf


class TestVipModeConfigOpts(unittest.TestCase):
    """Test the four new Phase-4 [loxilb] config opts."""

    def setUp(self):
        self.conf = _fresh_conf()

    def tearDown(self):
        self.conf.reset()
        self.conf.clear()

    # T1: vip_mode default
    def test_vip_mode_default_is_l2_aap(self):
        self.assertEqual(self.conf.loxilb.vip_mode, "l2_aap")

    # T2: vip_mode accepts 'bgp'
    def test_vip_mode_accepts_bgp(self):
        self.conf.set_override("vip_mode", "bgp", group="loxilb")
        self.assertEqual(self.conf.loxilb.vip_mode, "bgp")

    # T3: vip_mode rejects invalid value (oslo.config raises on set_override too)
    def test_vip_mode_rejects_invalid(self):
        with self.assertRaises(Exception):
            self.conf.set_override("vip_mode", "invalid", group="loxilb")

    # T4: vm_boot_timeout default and presence
    def test_vm_boot_timeout_default(self):
        self.assertEqual(self.conf.loxilb.vm_boot_timeout, 600)

    def test_vm_boot_timeout_accepts_min(self):
        """min=60: setting to 60 must succeed."""
        self.conf.set_override("vm_boot_timeout", 60, group="loxilb")
        self.assertEqual(self.conf.loxilb.vm_boot_timeout, 60)

    def test_vm_boot_timeout_accepts_max(self):
        """max=1800: setting to 1800 must succeed."""
        self.conf.set_override("vm_boot_timeout", 1800, group="loxilb")
        self.assertEqual(self.conf.loxilb.vm_boot_timeout, 1800)

    # T5: health_poll_interval default and presence
    def test_health_poll_interval_default(self):
        self.assertEqual(self.conf.loxilb.health_poll_interval, 5)

    def test_health_poll_interval_accepts_min(self):
        """min=1: setting to 1 must succeed."""
        self.conf.set_override("health_poll_interval", 1, group="loxilb")
        self.assertEqual(self.conf.loxilb.health_poll_interval, 1)

    def test_health_poll_interval_accepts_max(self):
        """max=30: setting to 30 must succeed."""
        self.conf.set_override("health_poll_interval", 30, group="loxilb")
        self.assertEqual(self.conf.loxilb.health_poll_interval, 30)

    # T6: heartbeat_interval default and presence
    def test_heartbeat_interval_default(self):
        self.assertEqual(self.conf.loxilb.heartbeat_interval, 30)

    def test_heartbeat_interval_accepts_min(self):
        """min=5: setting to 5 must succeed."""
        self.conf.set_override("heartbeat_interval", 5, group="loxilb")
        self.assertEqual(self.conf.loxilb.heartbeat_interval, 5)

    def test_heartbeat_interval_accepts_max_bound_59(self):
        """max=59 (must be < 60 per D-10): setting to 59 must succeed."""
        self.conf.set_override("heartbeat_interval", 59, group="loxilb")
        self.assertEqual(self.conf.loxilb.heartbeat_interval, 59)


if __name__ == "__main__":
    unittest.main()
