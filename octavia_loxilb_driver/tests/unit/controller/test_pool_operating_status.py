"""Unit tests for controller_worker._operating_status_on_success pool-listener
keying (bug #43 pool-standalone-status).

Root cause (live c5.metal 2026-06-02): ``_operating_status_on_success`` returned
ONLINE for any admin-enabled pool, ignoring listener binding. octavia-tempest-
plugin ``test_pool.py`` (L450-474) asserts a pool's operating_status is:

  * ONLINE  — iff the pool is attached to a listener (live test), and
  * OFFLINE — if the pool sits directly on the LB (standalone), independent of
    members.

A standalone (listener-less) pool was over-reported ONLINE, failing the
5 PoolAPITest ``*_pool_standalone_create`` assertions with
``'OFFLINE' != 'ONLINE'``. These tests pin the listener-keyed contract and must
not regress #29/#31 (admin_state_up=false -> OFFLINE) nor #42 (member NO_MONITOR
when the pool has no health monitor).

NOTE: importing ``controller_worker`` requires the octavia runtime, so these
tests run in the box venv (/opt/stack/data/venv), not the local macOS env.
"""

import unittest
from unittest import mock


def _bootstrap_octavia_config():
    """Register octavia config opts so the flow import chain succeeds."""
    try:
        from octavia.common import config as octavia_config
        from oslo_config import cfg

        octavia_config.register_cli_opts()
        cfg.CONF(
            ["--config-file", "/etc/octavia/octavia.conf"], project="octavia"
        )
        return True
    except Exception:
        return False


_OCTAVIA_OK = _bootstrap_octavia_config()


def _pool(enabled=True, listeners=None, health_monitor=None):
    """Build a stand-in Octavia data-model pool.

    Octavia data models expose admin_state_up as ``.enabled`` and the listener
    association as ``.listeners`` (a list; empty for a standalone pool).
    """
    p = mock.Mock()
    p.enabled = enabled
    p.listeners = listeners if listeners is not None else []
    p.health_monitor = health_monitor
    return p


@unittest.skipUnless(
    _OCTAVIA_OK, "octavia runtime not importable in this env (run on box venv)"
)
class TestPoolOperatingStatus(unittest.TestCase):
    def setUp(self):
        from octavia_loxilb_driver.controller import controller_worker

        self.mod = controller_worker
        self.fn = controller_worker._operating_status_on_success
        self.const = controller_worker.constants

    def test_standalone_pool_is_offline(self):
        """A pool with NO listener binding -> OFFLINE (the failing case)."""
        pool = _pool(enabled=True, listeners=[])
        self.assertEqual(
            self.const.OFFLINE, self.fn("pool", pool)
        )

    def test_standalone_memberless_pool_is_offline(self):
        """Memberless standalone pool is still OFFLINE (listener-keyed)."""
        pool = _pool(enabled=True, listeners=[])
        self.assertEqual(self.const.OFFLINE, self.fn("pool", pool))

    def test_pool_with_listener_is_online(self):
        """A pool attached to a listener -> ONLINE even with no members."""
        pool = _pool(enabled=True, listeners=[mock.Mock(id="lst-1")])
        self.assertEqual(self.const.ONLINE, self.fn("pool", pool))

    def test_admin_down_pool_is_offline_even_with_listener(self):
        """#29/#31: admin_state_up=false wins over listener binding."""
        pool = _pool(enabled=False, listeners=[mock.Mock(id="lst-1")])
        self.assertEqual(self.const.OFFLINE, self.fn("pool", pool))

    def test_admin_down_via_update_dict_is_offline(self):
        """#29/#31: update dict admin_state_up=false -> OFFLINE."""
        pool = _pool(enabled=True, listeners=[mock.Mock(id="lst-1")])
        self.assertEqual(
            self.const.OFFLINE,
            self.fn("pool", pool, {"admin_state_up": False}),
        )

    # --- regression guards: do not break member NO_MONITOR (#42) ---

    def test_member_no_monitor_unchanged(self):
        """#42: member in a pool with no HM -> NO_MONITOR (must not regress)."""
        member = mock.Mock()
        member.enabled = True
        pool = _pool(enabled=True, listeners=[], health_monitor=None)
        self.assertEqual(
            self.const.NO_MONITOR, self.fn("member", member, pool=pool)
        )

    def test_member_with_monitor_online(self):
        """Member whose pool has an HM -> ONLINE (unchanged)."""
        member = mock.Mock()
        member.enabled = True
        pool = _pool(enabled=True, listeners=[], health_monitor=mock.Mock())
        self.assertEqual(
            self.const.ONLINE, self.fn("member", member, pool=pool)
        )


@unittest.skipUnless(
    _OCTAVIA_OK, "octavia runtime not importable in this env (run on box venv)"
)
class TestLoadBalancerOperatingStatus(unittest.TestCase):
    """#48 (B2): a disabled-created LB must report operating_status=OFFLINE.

    Root cause: ``create_load_balancer`` called ``_run_with_listener`` with the
    DEFAULT ``resource_operating_status='ONLINE'`` -> the status listener pushed
    ONLINE on flow SUCCESS -> failed octavia-tempest LoadBalancerScenarioTest
    (which asserts OPERATING_STATUS==OFFLINE for an admin_state_up=False LB).
    The fix threads ``_operating_status_on_success('loadbalancer', lb)`` (OFFLINE
    when ``not lb.enabled``) into the create_load_balancer call site.
    """

    def setUp(self):
        from octavia_loxilb_driver.controller import controller_worker

        self.mod = controller_worker
        self.fn = controller_worker._operating_status_on_success
        self.const = controller_worker.constants

    # --- helper-level (loadbalancer resource type) ---

    def test_helper_disabled_lb_is_offline(self):
        """_operating_status_on_success('loadbalancer', lb) -> OFFLINE when disabled."""
        lb = mock.Mock()
        lb.enabled = False
        self.assertEqual(self.const.OFFLINE, self.fn("loadbalancer", lb))

    def test_helper_enabled_lb_is_online(self):
        """_operating_status_on_success('loadbalancer', lb) -> ONLINE when enabled."""
        lb = mock.Mock()
        lb.enabled = True
        self.assertEqual(self.const.ONLINE, self.fn("loadbalancer", lb))

    # --- call-site (create_load_balancer threads OFFLINE) ---

    def _make_worker(self):
        worker = self.mod.LoxiLBControllerWorker.__new__(
            self.mod.LoxiLBControllerWorker
        )
        worker._strategy = None  # skip amphora_style bootstrap branch
        worker._lb_repo = mock.Mock()
        worker._lb_flows = mock.Mock()
        return worker

    def _lb(self, enabled):
        lb = mock.Mock()
        lb.enabled = enabled
        lb.listeners = []
        lb.pools = []
        return lb

    def _drive_create(self, enabled):
        worker = self._make_worker()
        lb = self._lb(enabled)
        captured = {}

        def _fake_run_with_listener(*args, **kwargs):
            captured["resource_operating_status"] = kwargs.get(
                "resource_operating_status"
            )

        with mock.patch.object(worker, "_repo_get", return_value=lb), \
                mock.patch.object(
                    worker, "_run_with_listener",
                    side_effect=_fake_run_with_listener,
                ), \
                mock.patch.object(
                    self.mod.CONF, "loxilb", create=True
                ):
            # deployment_topology must NOT be amphora_style (skip bootstrap).
            self.mod.CONF.loxilb.deployment_topology = "external"
            self.mod.CONF.loxilb.default_topology = "SINGLE"
            worker.create_load_balancer("lb-001", "subnet-001")
        return captured

    def test_create_disabled_lb_threads_offline(self):
        """create_load_balancer threads OFFLINE for a disabled (admin-down) LB."""
        captured = self._drive_create(enabled=False)
        self.assertEqual(
            self.const.OFFLINE, captured["resource_operating_status"]
        )

    def test_create_enabled_lb_threads_online(self):
        """Regression: an enabled LB still reports ONLINE."""
        captured = self._drive_create(enabled=True)
        self.assertEqual(
            self.const.ONLINE, captured["resource_operating_status"]
        )


if __name__ == "__main__":
    unittest.main()
