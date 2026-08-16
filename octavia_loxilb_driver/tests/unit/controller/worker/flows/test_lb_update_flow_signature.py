"""Regression test for bug #49: load-balancer-update flow signature mismatch.

Live root cause (debug/lb-update-flow-signature.md):
``controller_worker.update_load_balancer`` calls
``self._lb_flows.get_update_load_balancer_flow(topology)`` — passing the
topology string positionally, exactly like its sibling caller
``get_create_load_balancer_flow(topology)`` (controller_worker.py:306-310).
But ``LoadBalancerFlows.get_update_load_balancer_flow`` was declared
``(self)`` with no parameters (loadbalancer_flows.py:153), so the call raised
``TypeError: get_update_load_balancer_flow() takes 1 positional argument but 2
were given`` the instant the RPC arrived. The flow never ran, the load balancer
stayed PENDING_UPDATE, and the LoadBalancerScenarioTest enable phase
(``loadbalancer set --enable`` after a disabled create — unblocked by #48)
wedged.

Fix: ``get_update_load_balancer_flow`` must accept the ``topology`` argument
its caller already passes, matching the ``get_create_load_balancer_flow``
convention (and the #34 listener-flow fix). The argument is optional and the
update flow body does not use it, so store/requires/provides wiring is
unaffected.
"""

import inspect

from octavia_loxilb_driver.tests.unit import base


def _load_loadbalancer_flows():
    # loadbalancer_flows pulls in taskflow/networkx which may be unavailable in
    # the pure-python dev env; skip cleanly rather than erroring at collection
    # time.
    try:
        from octavia_loxilb_driver.controller.worker.flows import (
            loadbalancer_flows,
        )
    except Exception:  # pragma: no cover - env-dependent
        return None
    return loadbalancer_flows


class TestLBUpdateFlowSignature(base.TestCase):
    """bug #49 — get_update_load_balancer_flow must accept the topology arg."""

    def setUp(self):
        super().setUp()
        self.loadbalancer_flows = _load_loadbalancer_flows()
        if self.loadbalancer_flows is None:
            self.skipTest("loadbalancer_flows not importable in this env")

    def test_get_update_lb_flow_accepts_topology_positional_arg(self):
        loadbalancer_flows = self.loadbalancer_flows
        flows = loadbalancer_flows.LoadBalancerFlows()
        # The caller (controller_worker.update_load_balancer) invokes this with
        # the topology string positionally. It must not raise TypeError.
        try:
            flow = flows.get_update_load_balancer_flow("SINGLE")
        except TypeError as e:  # pragma: no cover - this is the bug we guard
            self.fail(
                "get_update_load_balancer_flow rejected the topology argument "
                f"its caller passes (bug #49): {e}"
            )
        self.assertIsNotNone(flow)

    def test_get_update_lb_flow_signature_matches_caller_contract(self):
        # Defensive: the parameter is optional so a no-arg call still works.
        loadbalancer_flows = self.loadbalancer_flows
        sig = inspect.signature(
            loadbalancer_flows.LoadBalancerFlows.get_update_load_balancer_flow
        )
        params = [p for p in sig.parameters if p != "self"]
        self.assertTrue(
            len(params) >= 1,
            "get_update_load_balancer_flow must accept at least one positional "
            "argument (topology) to match its controller_worker caller",
        )
