"""Regression test: cascade-delete must sweep the health monitor mapping row.

Bug (HM-mapping cascade leak): ``loadbalancer delete --cascade`` ran the
children flow (delete members / listeners / pools) but NEVER deleted the pools'
health monitors, so every cascade-deleted LB orphaned its health monitor's
``loxilb_resource_mapping`` row. On a clean-slate box this surfaced as N orphan
``healthmonitor`` rows in ``octavia.loxilb_resource_mapping`` with 0 members /
0 LBs — a direct violation of the project's zero-leak contract.

The fix adds ``DeleteAllHealthMonitorsInLoxiLB`` to the cascade children flow.
It iterates ``pool.health_monitor`` and calls ``HealthMonitorDriver.delete``,
whose existing path removes the HM's mapping row.

These tests FAIL on the pre-fix tree (no such task in the flow / the task did
not exist) and PASS once the HM is swept on cascade.
"""

import unittest
from unittest import mock


def _make_hm_cascade_task(resource_mapper):
    """Build DeleteAllHealthMonitorsInLoxiLB without running __init__ I/O.

    __init__ constructs a real LoxiLBAPIClient + store; bypass it via __new__
    and inject a HealthMonitorDriver wired to the supplied mapper.
    """
    from octavia_loxilb_driver.controller.worker.tasks import loxilb_tasks
    from octavia_loxilb_driver.driver.healthmonitor_driver import (
        HealthMonitorDriver,
    )

    task = loxilb_tasks.DeleteAllHealthMonitorsInLoxiLB.__new__(
        loxilb_tasks.DeleteAllHealthMonitorsInLoxiLB
    )
    hm_driver = HealthMonitorDriver.__new__(HealthMonitorDriver)
    hm_driver.api_client = mock.MagicMock()
    hm_driver.resource_mapper = resource_mapper
    hm_driver.config = mock.MagicMock()
    task.health_monitor_driver = hm_driver
    return loxilb_tasks, task


def _ns(**kwargs):
    obj = mock.MagicMock()
    for k, v in kwargs.items():
        setattr(obj, k, v)
    return obj


class TestCascadeDeleteSweepsHMMapping(unittest.TestCase):
    def setUp(self):
        self.hm_id = "fdaaf272-1111-2222-3333-444455556666"
        self.pool_id = "11111111-aaaa-bbbb-cccc-222222222222"
        self.lb_id = "05cb193a-db96-44a3-823b-7aac42325fea"

        # The mapping store reports the HM mapping row exists (so the per-HM
        # delete path actually invokes delete_resource_mapping for it).
        self.mapper = mock.MagicMock()
        self.mapper.get_by_octavia_id.return_value = "svc-name"

        hm = _ns(id=self.hm_id, pool_id=self.pool_id)
        member = _ns(id="mem-1", address="10.0.0.46", ip_address="10.0.0.46")
        pool = _ns(
            id=self.pool_id,
            protocol="TCP",
            members=[member],
            health_monitor=hm,
        )
        # Server data_model LB with one pool that has a health monitor.
        self.lb = _ns(id=self.lb_id, pools=[pool], listeners=[])

    def test_cascade_hm_task_deletes_hm_mapping_row(self):
        """The cascade HM task removes the HM's resource_mapping row."""
        module, task = _make_hm_cascade_task(self.mapper)

        # Avoid touching a per-LB VM endpoint / real probe teardown.
        with mock.patch.object(
            module, "_vm_api_client", return_value=mock.MagicMock()
        ), mock.patch.object(
            task.health_monitor_driver,
            "_get_pool_members",
            return_value=[],
        ), mock.patch.object(
            task.health_monitor_driver, "_delete_endpoint_probes"
        ):
            task.execute(self.lb)

        self.mapper.delete_resource_mapping.assert_called_once_with(self.hm_id)

    def test_cascade_flow_includes_hm_delete_task(self):
        """The cascade children flow must contain the HM-delete task."""
        try:
            from octavia_loxilb_driver.controller.worker.flows import (
                loadbalancer_flows,
            )
        except Exception:  # pragma: no cover - env-dependent (octavia server)
            self.skipTest("loadbalancer_flows not importable in this env")

        flows = loadbalancer_flows.LoadBalancerFlows()
        cascade_flow = flows._get_cascade_delete_children_flow()
        task_classes = {type(node).__name__ for node, _ in cascade_flow.iter_nodes()}
        self.assertIn("DeleteAllHealthMonitorsInLoxiLB", task_classes)


if __name__ == "__main__":
    unittest.main()
