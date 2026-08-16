"""Assert the listener flows wire the #41 SG-open/close tasks.

Bug #41: the loxilb VM VIP-NIC security group must be opened for the listener
protocol+port on listener create and closed on delete. These tests assert the
SG tasks (LoxiLBOpenListenerSG / LoxiLBCloseListenerSG) are present in the
create / fully-populated-create / delete listener flows.

The listener flow module pulls the octavia runtime (task_utils reads
CONF.controller_worker at import), so this is skip-guarded for the local dev env
and runs in the box venv.
"""

import unittest


def _bootstrap_octavia_config():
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


def _task_class_names(flow):
    """Recursively collect task class names from a taskflow flow."""
    names = []
    for node in flow:
        if hasattr(node, "__iter__") and not hasattr(node, "execute"):
            names.extend(_task_class_names(node))
        else:
            names.append(type(node).__name__)
    return names


@unittest.skipUnless(
    _OCTAVIA_OK, "octavia runtime not importable in this env (run on box venv)"
)
class TestListenerSGWiring(unittest.TestCase):
    def setUp(self):
        from octavia_loxilb_driver.controller.worker.flows import (
            listener_flows,
        )

        self.flows = listener_flows.ListenerFlows()

    def test_create_flow_opens_sg(self):
        flow = self.flows.get_create_listener_flow()
        self.assertIn("LoxiLBOpenListenerSG", _task_class_names(flow))

    def test_fully_populated_create_flow_opens_sg(self):
        flow = self.flows.get_fully_populated_create_listener_flow()
        self.assertIn("LoxiLBOpenListenerSG", _task_class_names(flow))

    def test_delete_flow_closes_sg(self):
        flow = self.flows.get_delete_listener_flow()
        self.assertIn("LoxiLBCloseListenerSG", _task_class_names(flow))


if __name__ == "__main__":
    unittest.main()
