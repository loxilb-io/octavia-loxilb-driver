"""CI guard: the `deployment_topology` help text must describe both strategies truthfully.

The help string used to end with ``'amphora_style' = driver-managed LoxiLB VMs
(Phase 4 - currently raises NotImplementedError)``. That was false:
``octavia_loxilb_driver/strategy/amphora_style.py`` is a fully implemented strategy,
and this text is what ``oslo-config-generator`` renders into the operator-facing
config reference - so the headline feature was documented as unimplemented.

Also pins the option's contract (default + both accepted choices) so the help text
and the behaviour cannot drift apart.
"""

import unittest

from oslo_config import cfg

from octavia_loxilb_driver.common.config import list_opts, register_opts


def _fresh_conf():
    """Return a fresh oslo.config ConfigOpts with loxilb opts registered."""
    conf = cfg.ConfigOpts()
    register_opts(conf)
    return conf


def _deployment_topology_opt():
    for _group, opts in list_opts():
        for opt in opts:
            if opt.name == "deployment_topology":
                return opt
    raise AssertionError("deployment_topology is not exposed by list_opts()")


class TestDeploymentTopologyOpt(unittest.TestCase):
    """`deployment_topology` default, choices, and truthful help."""

    def setUp(self):
        self.conf = _fresh_conf()

    def tearDown(self):
        self.conf.reset()
        self.conf.clear()

    def test_default_is_external(self):
        self.assertEqual(self.conf.loxilb.deployment_topology, "external")

    def test_accepts_external(self):
        self.conf.set_override("deployment_topology", "external", group="loxilb")
        self.assertEqual(self.conf.loxilb.deployment_topology, "external")

    def test_accepts_amphora_style(self):
        self.conf.set_override("deployment_topology", "amphora_style", group="loxilb")
        self.assertEqual(self.conf.loxilb.deployment_topology, "amphora_style")

    def test_help_does_not_claim_amphora_style_is_unimplemented(self):
        help_text = _deployment_topology_opt().help
        self.assertNotIn("NotImplementedError", help_text)
        self.assertNotIn("Phase 4", help_text)

    def test_help_describes_both_strategies(self):
        help_text = _deployment_topology_opt().help
        self.assertIn("external", help_text)
        self.assertIn("amphora_style", help_text)


if __name__ == "__main__":
    unittest.main()
