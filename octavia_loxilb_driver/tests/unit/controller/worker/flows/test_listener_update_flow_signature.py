"""Regression test for bug #34 (second root cause): listener-update flow
signature mismatch.

Live root cause (debug/listener-update-vm-unreachable.md):
``controller_worker.update_listener`` calls
``self._listener_flows.get_update_listener_flow(topology)`` — passing the
topology string positionally, exactly like its sibling callers
get_create_listener_flow(topology) / get_update_pool_flow(topology) /
get_update_health_monitor_flow(topology). But ListenerFlows
.get_update_listener_flow was declared ``(self)`` with no parameters, so the
call raised ``TypeError: get_update_listener_flow() takes 1 positional argument
but 2 were given`` the instant the RPC arrived. The flow never ran, the listener
stayed PENDING_UPDATE, and the tempest ListenerAPITest class timed out at 300s
(issue #34) and cascaded.

Fix: ``get_update_listener_flow`` must accept the ``topology`` argument its
caller already passes, matching the get_create_listener_flow /
get_update_pool_flow / get_update_health_monitor_flow convention.
"""

import inspect

from octavia_loxilb_driver.tests.unit import base


def _load_listener_flows():
    # listener_flows pulls in taskflow/networkx which may be unavailable in the
    # pure-python dev env; skip cleanly rather than erroring at collection time.
    try:
        from octavia_loxilb_driver.controller.worker.flows import (
            listener_flows,
        )
    except Exception:  # pragma: no cover - env-dependent
        return None
    return listener_flows


class TestListenerUpdateFlowSignature(base.TestCase):
    """bug #34 — get_update_listener_flow must accept the topology argument."""

    def setUp(self):
        super().setUp()
        self.listener_flows = _load_listener_flows()
        if self.listener_flows is None:
            self.skipTest("listener_flows not importable in this env")

    def test_get_update_listener_flow_accepts_topology_positional_arg(self):
        listener_flows = self.listener_flows
        flows = listener_flows.ListenerFlows()
        # The caller (controller_worker.update_listener) invokes this with the
        # topology string positionally. It must not raise TypeError.
        try:
            flow = flows.get_update_listener_flow("SINGLE")
        except TypeError as e:  # pragma: no cover - this is the bug we guard
            self.fail(
                "get_update_listener_flow rejected the topology argument its "
                f"caller passes (bug #34): {e}"
            )
        self.assertIsNotNone(flow)

    def test_get_update_listener_flow_signature_matches_caller_contract(self):
        # Defensive: the parameter is optional so a no-arg call still works.
        listener_flows = self.listener_flows
        sig = inspect.signature(
            listener_flows.ListenerFlows.get_update_listener_flow
        )
        params = [p for p in sig.parameters if p != "self"]
        self.assertTrue(
            len(params) >= 1,
            "get_update_listener_flow must accept at least one positional "
            "argument (topology) to match its controller_worker caller",
        )
