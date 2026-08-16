"""Unit tests for Phase 9 Plan 03 new [loxilb] HA config opts.

Tests verify the new oslo.config options for driver-managed ACTIVE_STANDBY HA
are registered with correct defaults, choices, bounds and secret flags.

Behaviors tested (09-03 Task 1):
  - ha_mode default 'bfd', choices {'bfd','keepalived'} (D-03).
  - preempt default False (nopreempt, D-06).
  - auto_heal_enabled default True (D-07).
  - bfd_interval / bfd_retry are IntOpts with min/max bounds, defaults sourced
    from ha_config (live-observed 100000 us / 3 per 09-SPIKE.md).
  - keepalived auth_pass opt is registered secret=True (D-05 / T-09-05).
"""
import unittest

from oslo_config import cfg

from octavia_loxilb_driver.common import ha_config
from octavia_loxilb_driver.common.config import loxilb_opts, register_opts


def _fresh_conf():
    """Return a fresh oslo.config ConfigOpts with loxilb opts registered."""
    conf = cfg.ConfigOpts()
    register_opts(conf)
    return conf


def _find_opt(name):
    """Return the registered cfg.Opt object by name from loxilb_opts."""
    for opt in loxilb_opts:
        if opt.name == name:
            return opt
    return None


class TestHaConfigOpts(unittest.TestCase):
    """Test the new Phase-9 [loxilb] HA config opts."""

    def setUp(self):
        self.conf = _fresh_conf()

    def tearDown(self):
        self.conf.reset()
        self.conf.clear()

    # ha_mode -----------------------------------------------------------------
    def test_ha_mode_default_is_bfd(self):
        self.assertEqual(self.conf.loxilb.ha_mode, "bfd")

    def test_ha_mode_accepts_keepalived(self):
        self.conf.set_override("ha_mode", "keepalived", group="loxilb")
        self.assertEqual(self.conf.loxilb.ha_mode, "keepalived")

    def test_ha_mode_rejects_invalid(self):
        with self.assertRaises(Exception):
            self.conf.set_override("ha_mode", "vrrp", group="loxilb")

    # preempt (D-06) ----------------------------------------------------------
    def test_preempt_default_is_false(self):
        self.assertFalse(self.conf.loxilb.preempt)

    def test_preempt_delay_is_registered(self):
        # presence + non-negative bound; default may be 0
        self.assertIsNotNone(_find_opt("preempt_delay"))
        self.conf.set_override("preempt_delay", 5, group="loxilb")
        self.assertEqual(self.conf.loxilb.preempt_delay, 5)

    # auto_heal_enabled (D-07) ------------------------------------------------
    def test_auto_heal_enabled_default_is_true(self):
        self.assertTrue(self.conf.loxilb.auto_heal_enabled)

    # bfd timers --------------------------------------------------------------
    def test_bfd_interval_default_sourced_from_ha_config(self):
        self.assertEqual(
            self.conf.loxilb.bfd_interval, ha_config.DEFAULT_BFD_INTERVAL
        )

    def test_bfd_retry_default_sourced_from_ha_config(self):
        self.assertEqual(
            self.conf.loxilb.bfd_retry, ha_config.DEFAULT_BFD_RETRY
        )

    def test_bfd_interval_has_bounds(self):
        opt = _find_opt("bfd_interval")
        self.assertIsNotNone(opt)
        self.assertIsNotNone(opt.type.min)
        self.assertIsNotNone(opt.type.max)

    def test_bfd_retry_has_bounds(self):
        opt = _find_opt("bfd_retry")
        self.assertIsNotNone(opt)
        self.assertIsNotNone(opt.type.min)
        self.assertIsNotNone(opt.type.max)

    def test_bfd_retry_rejects_below_min(self):
        opt = _find_opt("bfd_retry")
        with self.assertRaises(Exception):
            self.conf.set_override(
                "bfd_retry", opt.type.min - 1, group="loxilb"
            )

    # keepalived auth_pass secret (D-05 / T-09-05) ----------------------------
    def test_auth_pass_opt_is_secret(self):
        opt = _find_opt("auth_pass")
        self.assertIsNotNone(opt)
        self.assertTrue(opt.secret)


if __name__ == "__main__":
    unittest.main()
