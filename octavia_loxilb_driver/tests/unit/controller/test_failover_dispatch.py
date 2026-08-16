"""Failover RPC dispatch-chain unit tests (Plan 07-01, HA-01 dispatch).

The five strategy-level failover tests (``tests/unit/strategy/test_amphora_style.py``
:519-773) cover ``AmphoraStyleStrategy.failover()`` itself — the teardown,
DB-replay, and ACTIVE/ERROR push semantics. They do NOT cover the RPC delegation
chain that gets a failover request from the wire to that strategy method:

    octavia-api
      -> provider_driver.loadbalancer_failover (RPC cast)
      -> Endpoints.loadbalancer_failover            (this file, Test 1 + Test 3)
           with lockutils.lock("loxilb-lb-<id>")
      -> LoxiLBControllerWorker.failover_load_balancer (this file, Test 2)
      -> AmphoraStyleStrategy.failover

This module closes that coverage gap:

- Test 1 — ``Endpoints.loadbalancer_failover`` extracts ``loadbalancer_id`` from
  kwargs and delegates to ``worker.failover_load_balancer(<id>)`` exactly once,
  inside the per-LB ``lockutils.lock("loxilb-lb-<id>")``.
- Test 3 (negative) — when ``worker.failover_load_balancer`` raises, the endpoint
  re-raises (the worker exception propagates) and does NOT push status itself
  (Pitfall 4 / WR-03: the strategy is the single push point; the endpoint only
  logs + re-raises — never ``status_pusher.push_lb_status`` in the endpoint layer).
- Test 2 — ``LoxiLBControllerWorker.failover_load_balancer`` delegates to
  ``self._strategy.failover(<id>)`` exactly once.

Import handling mirrors ``queue_endpoints/test_update_load_balancer_endpoint.py``:
``endpoints`` is imported with the heavy ``controller_worker`` module stubbed so
the endpoint class loads without taskflow/octavia (giving a meaningful signal in
the pure-python dev env). The worker test imports the real ``controller_worker``
and skips cleanly where the octavia/taskflow runtime is unavailable
(``hashlib.blake2b`` missing on some local builds — documented dev-env caveat).
"""

import sys
import unittest
from unittest import mock

LB_ID = "11111111-2222-3333-4444-555555555555"


def _load_endpoints_with_mocked_worker():
    """Import ``controller.queue.endpoints`` with the worker import stubbed.

    ``endpoints`` imports ``LoxiLBControllerWorker`` at module load, which pulls
    in taskflow. Replace the ``controller_worker`` module with a stub so the
    endpoint class (the unit under test) imports regardless of taskflow.
    Returns the endpoints module, or ``None`` if other deps are missing.
    """
    cw_stub = mock.MagicMock()
    cw_stub.LoxiLBControllerWorker = mock.MagicMock(name="LoxiLBControllerWorker")

    saved_cw = sys.modules.get(
        "octavia_loxilb_driver.controller.controller_worker"
    )
    saved_ep = sys.modules.pop(
        "octavia_loxilb_driver.controller.queue.endpoints", None
    )
    sys.modules["octavia_loxilb_driver.controller.controller_worker"] = cw_stub
    try:
        from octavia_loxilb_driver.controller.queue import endpoints
    except Exception:  # pragma: no cover - env-dependent
        return None
    finally:
        # Restore the real modules so we do not poison other tests.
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
    return endpoints


class TestFailoverEndpointDispatch(unittest.TestCase):
    """Endpoint layer: loadbalancer_failover -> worker.failover_load_balancer."""

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        endpoints = _load_endpoints_with_mocked_worker()
        if endpoints is None:
            self.skipTest("controller.queue.endpoints not importable in this env")
        self.endpoints_module = endpoints

    def _make_endpoints(self):
        ep = self.endpoints_module.Endpoints.__new__(
            self.endpoints_module.Endpoints
        )
        ep.worker = mock.MagicMock(name="worker")
        return ep

    def test_endpoint_delegates_to_worker_under_lock(self):
        """loadbalancer_failover(loadbalancer_id=..) -> worker once, under lock.

        Asserts the endpoint reads ``loadbalancer_id`` from kwargs, calls
        ``worker.failover_load_balancer(<id>)`` exactly once, and does so inside
        ``lockutils.lock("loxilb-lb-<id>")`` (the per-LB serialization).
        """
        ep = self._make_endpoints()

        with mock.patch.object(
            self.endpoints_module, "lockutils"
        ) as mock_lockutils:
            ep.loadbalancer_failover(
                mock.MagicMock(name="context"), loadbalancer_id=LB_ID
            )

        ep.worker.failover_load_balancer.assert_called_once_with(LB_ID)

        # Per-LB lock acquired with the canonical name pattern.
        mock_lockutils.lock.assert_called_once()
        lock_name = mock_lockutils.lock.call_args[0][0]
        self.assertEqual(lock_name, f"loxilb-lb-{LB_ID}")

    def test_endpoint_reraises_and_does_not_push_status(self):
        """Pitfall 4 / WR-03: on worker failure the endpoint re-raises and does
        NOT push status itself (the strategy is the single push point)."""
        ep = self._make_endpoints()
        ep.worker.failover_load_balancer.side_effect = RuntimeError("boom")

        # status_pusher must NOT be invoked from the endpoint layer. It is fine
        # if the endpoints module does not even reference status_pusher; guard
        # with create=True so the assertion is valid either way.
        with mock.patch.object(
            self.endpoints_module, "lockutils"
        ), mock.patch.object(
            self.endpoints_module,
            "status_pusher",
            create=True,
        ) as mock_pusher, self.assertRaises(RuntimeError):
            ep.loadbalancer_failover(
                mock.MagicMock(name="context"), loadbalancer_id=LB_ID
            )

        mock_pusher.push_lb_status.assert_not_called()


def _load_real_worker():
    """Import the real ``controller_worker`` (needs octavia/taskflow runtime).

    Returns the module, or ``None`` if the runtime is unavailable (local dev env
    without taskflow / a python build missing ``hashlib.blake2b``).
    """
    try:
        from octavia_loxilb_driver.controller import controller_worker
    except Exception:  # pragma: no cover - env-dependent
        return None
    return controller_worker


class TestFailoverWorkerDispatch(unittest.TestCase):
    """Worker layer: failover_load_balancer -> self._strategy.failover."""

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.module = _load_real_worker()
        if self.module is None:
            self.skipTest(
                "controller_worker not importable in this env "
                "(octavia/taskflow runtime required)"
            )

    def _make_worker(self, strategy):
        # __new__ bypasses __init__ (which does I/O / DB / RPC setup).
        worker = self.module.LoxiLBControllerWorker.__new__(
            self.module.LoxiLBControllerWorker
        )
        worker._strategy = strategy
        return worker

    def test_worker_delegates_to_strategy(self):
        """failover_load_balancer delegates to self._strategy.failover once."""
        strategy = mock.MagicMock(name="strategy")
        worker = self._make_worker(strategy)

        worker.failover_load_balancer(LB_ID)

        strategy.failover.assert_called_once_with(LB_ID)

    def test_worker_no_strategy_is_noop(self):
        """With no strategy configured, failover is a logged no-op (EXT-03)."""
        worker = self._make_worker(None)
        # Must not raise.
        worker.failover_load_balancer(LB_ID)


if __name__ == "__main__":
    unittest.main()
