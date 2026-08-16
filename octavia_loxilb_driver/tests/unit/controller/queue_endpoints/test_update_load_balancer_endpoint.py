"""Regression test for bug #50: LB-update endpoint reads PK from a kwarg the cast never sends.

Live root cause (debug/lb-update-loadbalancer-none-enable-wedge.md):
``provider_driver.loadbalancer_update`` casts
``update_load_balancer(intent_dict=new_intent.model_dump(), old_intent_dict=...)``
— it sends ``intent_dict``/``old_intent_dict`` and NOT a flat ``loadbalancer_id``
or ``loadbalancer_updates`` kwarg. But ``Endpoints.update_load_balancer`` read
``kwargs.get('loadbalancer_id')`` (-> None) and ``kwargs.get('loadbalancer_updates')``
(-> {}). The None LB id flowed to
``worker.update_load_balancer(None, {})`` ->
``_get_db_obj_until_pending_update(self._lb_repo, None)`` ->
``_repo_get(id=None)`` = None -> the tenacity predicate retried for 60s ->
``RetryError`` -> ``last_attempt.result()`` = None -> the update flow ran with
store ``LOADBALANCER=None``, the status listener pushed ACTIVE to lb=None, and
the real LB stayed PENDING_UPDATE (the LoadBalancerScenarioTest enable wedge).

This is the UPDATE twin of bugs #12 / #21 (sub-resource PK and delete PK both
come from ``intent_dict['id']``). The LB UPDATE endpoint was the last update
endpoint still on the raw flat-kwarg pattern; the 4 sibling update endpoints
(listener/pool/member/HM) already extract ``intent_dict['id']`` via
``_resource_id`` and so were never broken.

Fix: the endpoint must extract the LB id from ``intent_dict['id']`` (flat
fallback) and the updates from ``kwargs.get('loadbalancer_updates') or
_intent(kwargs)`` — mirroring the 4 working update endpoints. The shared
``_get_db_obj_until_pending_update`` helper is untouched, so the 4 working
paths cannot regress.

This test mocks out ``LoxiLBControllerWorker`` so ``endpoints`` is importable
without taskflow/networkx (unavailable in the pure-python dev env); it runs on
the box venv and skips cleanly elsewhere.
"""

import sys
from unittest import mock

from octavia_loxilb_driver.tests.unit import base


def _load_endpoints_with_mocked_worker():
    """Import controller.queue.endpoints with the worker import stubbed.

    ``endpoints`` imports ``LoxiLBControllerWorker`` at module load, which pulls
    in taskflow. We replace the controller_worker module with a stub so the
    endpoint class (the unit under test) imports regardless of taskflow.
    Returns (endpoints_module, FakeWorkerClass) or None if other deps missing.
    """
    fake_worker_cls = mock.MagicMock(name="LoxiLBControllerWorker")
    cw_stub = mock.MagicMock()
    cw_stub.LoxiLBControllerWorker = fake_worker_cls

    saved_cw = sys.modules.get(
        "octavia_loxilb_driver.controller.controller_worker"
    )
    saved_ep = sys.modules.pop(
        "octavia_loxilb_driver.controller.queue.endpoints", None
    )
    sys.modules["octavia_loxilb_driver.controller.controller_worker"] = cw_stub
    try:
        from octavia_loxilb_driver.controller.queue import (
            endpoints,
        )
    except Exception:  # pragma: no cover - env-dependent
        return None
    finally:
        # Restore the real module so we don't poison other tests.
        if saved_cw is not None:
            sys.modules[
                "octavia_loxilb_driver.controller.controller_worker"
            ] = saved_cw
        else:
            sys.modules.pop(
                "octavia_loxilb_driver.controller.controller_worker", None
            )
        if saved_ep is not None:
            sys.modules[
                "octavia_loxilb_driver.controller.queue.endpoints"
            ] = saved_ep
    return endpoints, fake_worker_cls


class TestUpdateLoadBalancerEndpoint(base.TestCase):
    """bug #50 — LB-update endpoint must read the PK from intent_dict, not a
    flat kwarg the provider cast never sends."""

    LB_ID = "3895c7a0-0000-0000-0000-000000000050"

    def setUp(self):
        super().setUp()
        loaded = _load_endpoints_with_mocked_worker()
        if loaded is None:
            self.skipTest("endpoints not importable in this env")
        self.endpoints_module, _ = loaded

    def _make_endpoints(self):
        ep = self.endpoints_module.Endpoints.__new__(
            self.endpoints_module.Endpoints
        )
        ep.worker = mock.MagicMock(name="worker")
        return ep

    def test_update_lb_forwards_id_from_intent_dict(self):
        """The cast sends intent_dict (with 'id'), NOT a flat loadbalancer_id.

        The endpoint must forward the REAL LB id (not None) to the worker so the
        update flow runs against the real LB instead of LOADBALANCER=None.
        """
        ep = self._make_endpoints()

        # Exactly the kwargs provider_driver.loadbalancer_update casts:
        intent_dict = {
            "id": self.LB_ID,
            "admin_state_up": True,
            "name": "asu-lb1",
            "project_id": "proj",
            "vip_address": "10.0.0.4",
        }
        old_intent_dict = dict(intent_dict, admin_state_up=False)

        ep.update_load_balancer(
            mock.MagicMock(name="context"),
            intent_dict=intent_dict,
            old_intent_dict=old_intent_dict,
        )

        ep.worker.update_load_balancer.assert_called_once()
        forwarded_id = ep.worker.update_load_balancer.call_args[0][0]
        self.assertEqual(
            forwarded_id,
            self.LB_ID,
            "bug #50: update_load_balancer must forward the LB id from "
            "intent_dict['id'] (the cast sends intent_dict, not a flat "
            f"loadbalancer_id); got {forwarded_id!r}",
        )
        self.assertIsNotNone(
            forwarded_id,
            "bug #50: a None LB id wedges the LB at PENDING_UPDATE on enable",
        )
