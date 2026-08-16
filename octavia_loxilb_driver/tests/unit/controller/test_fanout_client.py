"""Unit tests for _FanoutAPIClient (B2 / HA-AS-03).

The amphora_style A/S pair must carry identical LB rules on BOTH nodes so the
BACKUP can serve traffic immediately on failover. _vm_api_client returns a
_FanoutAPIClient that transparently forwards every sub-driver call to all pair
nodes — the sub-drivers and task call sites are unchanged.
"""
import unittest
from unittest.mock import MagicMock

from octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks import (
    _FanoutAPIClient,
)


class TestFanoutAPIClient(unittest.TestCase):
    def test_method_fans_out_to_all_nodes_returns_primary(self):
        c0, c1 = MagicMock(), MagicMock()
        c0.create_loadbalancer.return_value = {"node": 0}
        c1.create_loadbalancer.return_value = {"node": 1}

        fan = _FanoutAPIClient([c0, c1])
        result = fan.create_loadbalancer({"x": 1})

        c0.create_loadbalancer.assert_called_once_with({"x": 1})
        c1.create_loadbalancer.assert_called_once_with({"x": 1})
        # Primary (index 0) is authoritative for the return value.
        self.assertEqual(result, {"node": 0})

    def test_secondary_failure_is_best_effort_no_raise(self):
        c0, c1 = MagicMock(), MagicMock()
        c0.delete_loadbalancer_rule.return_value = True
        c1.delete_loadbalancer_rule.side_effect = RuntimeError("node down")

        fan = _FanoutAPIClient([c0, c1])
        # A down BACKUP (mid-rebuild) must NOT fail an otherwise-good op.
        self.assertTrue(fan.delete_loadbalancer_rule("k"))
        c0.delete_loadbalancer_rule.assert_called_once()
        c1.delete_loadbalancer_rule.assert_called_once()

    def test_primary_failure_raises(self):
        c0, c1 = MagicMock(), MagicMock()
        c0.create_loadbalancer.side_effect = RuntimeError("primary down")

        fan = _FanoutAPIClient([c0, c1])
        with self.assertRaises(RuntimeError):
            fan.create_loadbalancer({})
        # Primary raised at idx 0 -> secondary is never attempted.
        c1.create_loadbalancer.assert_not_called()

    def test_endpoints_property_returns_primary(self):
        c0, c1 = MagicMock(), MagicMock()
        c0.endpoints = [{"url": "http://a:11111"}]

        fan = _FanoutAPIClient([c0, c1])
        self.assertEqual(fan.endpoints, [{"url": "http://a:11111"}])

    def test_single_node_still_fans_through(self):
        c0 = MagicMock()
        c0.create_loadbalancer.return_value = {"ok": True}

        fan = _FanoutAPIClient([c0])
        self.assertEqual(fan.create_loadbalancer({}), {"ok": True})
        c0.create_loadbalancer.assert_called_once()


if __name__ == "__main__":
    unittest.main()
