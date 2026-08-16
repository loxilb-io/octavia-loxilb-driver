"""CI guard: `octavia-loxilb-setup` must not print the provider-agent instruction.

``configure_octavia()`` used to tell operators:

    2. Add 'loxilb' to enabled_provider_agents in [driver_agent]

That is wrong and actively harmful. ``pyproject.toml`` declares only an
``octavia.api.drivers`` entry point - there is no
``octavia.driver_agent.provider_agents`` entry point for octavia-driver-agent to
load, so following the instruction breaks the driver-agent. (``README.md`` has
always said the opposite, correctly.)

The file is read as TEXT rather than imported-and-run: ``configure_octavia`` needs a
live ``openstack.connect()`` session and argparse namespace, and the assertion is
about what the source prints, not about runtime behaviour.
"""

import pathlib
import re
import unittest

import octavia_loxilb_driver

SETUP_PATH = pathlib.Path(octavia_loxilb_driver.__file__).parent / "cmd" / "setup.py"

NUMBERED_STEP = re.compile(r'print_info\(\s*"(\d+)\.')


class TestSetupManualSteps(unittest.TestCase):
    """The printed manual-configuration checklist must be correct and sequential."""

    def setUp(self):
        self.source = SETUP_PATH.read_text()

    def test_setup_source_is_readable(self):
        self.assertTrue(SETUP_PATH.is_file(), f"cmd/setup.py missing at {SETUP_PATH}")
        self.assertIn("def configure_octavia", self.source)

    def test_no_enabled_provider_agents_instruction(self):
        self.assertNotIn(
            "enabled_provider_agents",
            self.source,
            "octavia-loxilb-setup must not tell operators to register loxilb as a "
            "provider agent - the driver ships no octavia.driver_agent."
            "provider_agents entry point and octavia-driver-agent would fail to "
            "load it",
        )

    def test_numbered_steps_are_sequential(self):
        steps = NUMBERED_STEP.findall(self.source)
        self.assertEqual(
            ["1", "2", "3", "4", "5"],
            steps,
            f"manual steps are not a gapless 1..5 sequence: {steps}",
        )


if __name__ == "__main__":
    unittest.main()
