"""Unit tests for octavia_loxilb_driver.common.ha_config template builders.

Verifies the per-node cloud-init/user_data builders for the two HA modes
(native BFD default, keepalived alternative) emit the launch-flag and config
value shapes confirmed against the upstream LoxiLB CICD references (NOT vendored
in this repo — read them in loxilb-io/loxilb):
  - loxilb-io/loxilb -> cicd/common.sh -> get_llb_peerIP()  (--cluster/--self/--ka)
  - loxilb-io/loxilb -> cicd/ha1/keepalived_config/  (keepalived.conf, notify.sh)

Decisions covered: D-03 (both modes behind ha_mode), D-04 (bfd default co-enables
xSync via --cluster), D-05 (keepalived path ALSO passes --cluster/--self, no --ka),
D-06 (nopreempt default). Security: keepalived auth_pass is a passed-in secret,
NEVER the literal "1111" (threat T-09-01).
"""

import unittest

from octavia_loxilb_driver.common import ha_config


class TestBuildBfdUserData(unittest.TestCase):
    """build_bfd_user_data emits cloud-init with the native BFD launch flags."""

    def test_node0_cluster_self_ka_flags(self):
        out = ha_config.build_bfd_user_data(
            idx=0, peer_ip="10.0.0.6", self_ip="10.0.0.5"
        )
        self.assertIn("--cluster=10.0.0.6", out)
        self.assertIn("--self=0", out)
        self.assertIn("--ka=10.0.0.6:10.0.0.5", out)

    def test_node1_cluster_self_ka_flags(self):
        out = ha_config.build_bfd_user_data(
            idx=1, peer_ip="10.0.0.5", self_ip="10.0.0.6"
        )
        self.assertIn("--cluster=10.0.0.5", out)
        self.assertIn("--self=1", out)
        self.assertIn("--ka=10.0.0.5:10.0.0.6", out)

    def test_writes_systemd_dropin_and_reloads(self):
        """Mechanism A (Pitfall 1): systemd drop-in override + daemon-reload+restart."""
        out = ha_config.build_bfd_user_data(
            idx=0, peer_ip="10.0.0.6", self_ip="10.0.0.5"
        )
        self.assertIn(
            "/etc/systemd/system/loxilb.service.d/ha.conf", out
        )
        self.assertIn("daemon-reload", out)
        self.assertIn("restart loxilb", out)

    def test_is_cloud_init_user_data(self):
        out = ha_config.build_bfd_user_data(
            idx=0, peer_ip="10.0.0.6", self_ip="10.0.0.5"
        )
        # cloud-config user_data must start with the cloud-config shebang marker.
        self.assertTrue(out.lstrip().startswith("#cloud-config"))

    def test_bfd_interval_and_retry_injectable(self):
        out = ha_config.build_bfd_user_data(
            idx=0,
            peer_ip="10.0.0.6",
            self_ip="10.0.0.5",
            bfd_interval=200000,
            bfd_retry=5,
        )
        self.assertIn("200000", out)
        self.assertIn("5", out)

    def test_idx_constrained_to_0_or_1(self):
        with self.assertRaises(ValueError):
            ha_config.build_bfd_user_data(
                idx=2, peer_ip="10.0.0.6", self_ip="10.0.0.5"
            )

    def test_none_peer_emits_standalone_self_no_cluster_or_ka(self):
        """CR-01: with peer_ip unknown pre-boot, emit a VALID standalone boot
        (--self only) instead of a broken --cluster=None --ka=None:None."""
        out = ha_config.build_bfd_user_data(
            idx=1, peer_ip=None, self_ip=None
        )
        self.assertIn("--self=1", out)
        self.assertNotIn("--cluster=None", out)
        self.assertNotIn("--ka=None", out)
        self.assertNotIn("None:None", out)
        # The loxilb ExecStart launch line must be a clean standalone --self
        # (no --cluster / --ka token). Assert on the ExecStart line specifically
        # (the header comment legitimately mentions "--cluster" in prose).
        exec_lines = [
            ln for ln in out.splitlines()
            if "ExecStart=/usr/local/sbin/loxilb" in ln
        ]
        self.assertEqual(len(exec_lines), 1)
        self.assertNotIn("--cluster", exec_lines[0])
        self.assertNotIn("--ka", exec_lines[0])
        self.assertIn("--self=1", exec_lines[0])
        # Still a valid cloud-config that restarts loxilb.
        self.assertTrue(out.lstrip().startswith("#cloud-config"))
        self.assertIn("restart loxilb", out)

    def test_none_peer_per_node_self_index_distinct(self):
        """CR-01: each node still gets its distinct load-bearing --self index."""
        out0 = ha_config.build_bfd_user_data(idx=0, peer_ip=None, self_ip=None)
        out1 = ha_config.build_bfd_user_data(idx=1, peer_ip=None, self_ip=None)
        self.assertIn("--self=0", out0)
        self.assertIn("--self=1", out1)


class TestBuildKeepalivedUserData(unittest.TestCase):
    """build_keepalived_user_data emits keepalived.conf + notify.sh + --cluster."""

    def _build(self, idx=0, **kwargs):
        defaults = dict(
            idx=idx,
            peer_ip="10.0.0.6",
            self_ip="10.0.0.5",
            vip="10.0.0.100",
            vip_nic="eth1",
            vrid=101,
            auth_pass="s3cr3t-generated",
        )
        defaults.update(kwargs)
        return ha_config.build_keepalived_user_data(**defaults)

    def test_emits_vrrp_instance_with_vrid(self):
        out = self._build()
        self.assertIn("vrrp_instance default", out)
        self.assertIn("virtual_router_id 101", out)

    def test_vrid_identical_for_both_nodes(self):
        out0 = self._build(idx=0)
        out1 = self._build(idx=1, peer_ip="10.0.0.5", self_ip="10.0.0.6")
        self.assertIn("virtual_router_id 101", out0)
        self.assertIn("virtual_router_id 101", out1)

    def test_notify_posts_cistate(self):
        out = self._build()
        self.assertIn("/config/cistate", out)

    def test_also_emits_cluster_self_for_xsync_no_ka(self):
        """D-05: keepalived must ALSO pass --cluster/--self (no --ka) for xSync."""
        out = self._build(idx=0)
        self.assertIn("--cluster=10.0.0.6", out)
        self.assertIn("--self=0", out)
        self.assertNotIn("--ka=", out)

    def test_auth_pass_from_secret_arg_not_literal_1111(self):
        out = self._build(auth_pass="my-real-secret")
        self.assertIn("my-real-secret", out)
        self.assertNotIn("auth_pass 1111", out)

    def test_missing_secret_does_not_use_hardcoded_constant(self):
        """Calling without a usable secret must not silently emit a constant."""
        with self.assertRaises((ValueError, TypeError)):
            ha_config.build_keepalived_user_data(
                idx=0,
                peer_ip="10.0.0.6",
                self_ip="10.0.0.5",
                vip="10.0.0.100",
                vip_nic="eth1",
                vrid=101,
                auth_pass="",
            )

    def test_nopreempt_default(self):
        """D-06: nopreempt emitted unless preempt=True."""
        out = self._build(idx=0)
        self.assertIn("nopreempt", out)

    def test_preempt_true_omits_nopreempt(self):
        out = self._build(idx=0, preempt=True)
        self.assertNotIn("nopreempt", out)

    def test_is_cloud_init_user_data(self):
        out = self._build()
        self.assertTrue(out.lstrip().startswith("#cloud-config"))


if __name__ == "__main__":
    unittest.main()
