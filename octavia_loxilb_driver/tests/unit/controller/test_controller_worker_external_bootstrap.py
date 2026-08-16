"""External-mode EXT-04 bootstrap wire-in tests — Phase 11 plan 03 (Wave 1).

Closes RESEARCH Pitfall 1 / Open Q1 (the EXT-04 security threat surface for this
phase): ``ExternalClusterStrategy.bootstrap()`` — which holds the cross-tenant
VIP:port:proto collision check (``_check_vip_collision`` inside ``with_lb_locked``)
— is gated on ``deployment_topology == "amphora_style"`` and is therefore NEVER
called on the external create path, so EXT-04 isolation is not enforced LIVE in
external mode.

These tests prove that when ``CONF.loxilb.deployment_topology == "external"``,
``create_load_balancer`` invokes ``self._strategy.bootstrap(lb_intent)`` (the
EXT-04 check) BEFORE the CRUD flow, does NO VM provisioning (D-01: external boots
no driver VM — no ``pair_bootstrap``), pushes ``provisioning_status=ERROR`` and
returns on a collision/intent-build failure (no half-created LB, T-11-07), and
leaves the amphora_style path unchanged (regression guard).

The worker-layer tests import the REAL controller_worker (octavia/taskflow
runtime). Where that runtime is unavailable (local dev env without octavia's
base_taskflow — documented caveat, memory local-dev-env-missing-runtime-deps),
they skip cleanly. Importing test_amphora_style installs the octavia sys.modules
stub so the real worker is importable here.
"""
import unittest
from types import SimpleNamespace
from unittest import mock

# Install the octavia sys.modules stub (octavia/taskflow are not installed in the
# local dev env) BEFORE importing controller_worker, so the real worker is
# importable and these dispatch tests run rather than skip. Harmless when octavia
# IS installed (the stub installer is a no-op when 'octavia' is already loaded).
from octavia_loxilb_driver.tests.unit.strategy import (  # noqa: F401
    test_amphora_style,
)

LB_ID = "11111111-2222-3333-4444-555555555555"


def _load_real_worker():
    """Import the real controller_worker, or None if the runtime is missing."""
    try:
        from octavia_loxilb_driver.controller import controller_worker
    except Exception:  # pragma: no cover - env-dependent
        return None
    return controller_worker


class _ExternalBootstrapBase(unittest.TestCase):
    """Shared seam-mocking for the external create-dispatch tests."""

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.module = _load_real_worker()
        if self.module is None:
            self.skipTest(
                "controller_worker not importable in this env "
                "(octavia/taskflow runtime required)"
            )

    def _make_worker(self, strategy, lb):
        """Build a worker with __init__ bypassed and the DB/flow seams mocked."""
        worker = self.module.LoxiLBControllerWorker.__new__(
            self.module.LoxiLBControllerWorker
        )
        worker._strategy = strategy
        worker._lb_repo = mock.MagicMock(name="lb_repo")
        worker._repo_get = mock.MagicMock(return_value=lb)
        worker._repo_update = mock.MagicMock()
        worker._run_with_listener = mock.MagicMock()
        worker._lb_flows = mock.MagicMock()
        return worker

    @staticmethod
    def _make_lb():
        return SimpleNamespace(
            id=LB_ID,
            listeners=[],
            pools=[],
            enabled=True,
            provisioning_status="PENDING_CREATE",
        )

    def _patch_conf(self, deployment_topology, default_topology="SINGLE"):
        return mock.patch.object(
            self.module,
            "CONF",
            SimpleNamespace(
                loxilb=SimpleNamespace(
                    default_topology=default_topology,
                    deployment_topology=deployment_topology,
                )
            ),
        )

    @staticmethod
    def _patch_intent(return_value=None, side_effect=None):
        """Patch LoadBalancer.from_octavia at its import site in the schema."""
        target = (
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer."
            "LoadBalancer.from_octavia"
        )
        if side_effect is not None:
            return mock.patch(target, side_effect=side_effect)
        return mock.patch(target, return_value=return_value)

    @staticmethod
    def _patch_status_pusher():
        return mock.patch(
            "octavia_loxilb_driver.common.status_pusher.push_lb_status"
        )


class TestExternalBootstrapWireIn(_ExternalBootstrapBase):
    """create_load_balancer wires ExternalClusterStrategy.bootstrap() in
    external mode (EXT-04 live enforcement — RESEARCH Pitfall 1 / Open Q1)."""

    def test_external_create_invokes_bootstrap_once(self):
        """external mode -> bootstrap(lb_intent) is called exactly once with the
        intent built via LoadBalancer.from_octavia(lb)."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        sentinel_intent = mock.sentinel.lb_intent
        with self._patch_conf(deployment_topology="external"), self._patch_intent(
            return_value=sentinel_intent
        ):
            worker.create_load_balancer(LB_ID, "vip-subnet")
        strategy.bootstrap.assert_called_once_with(sentinel_intent)

    def test_external_create_does_no_vm_provisioning(self):
        """external bootstrap does NOT call pair_bootstrap regardless of the
        default_topology (D-01/D-07: external boots no driver VM; A/S role is
        provisioning-owned, not a create-time bootstrap)."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        # Even with the cloud default set to ACTIVE_STANDBY, external must NOT
        # drive a VM-pair bootstrap.
        with self._patch_conf(
            deployment_topology="external", default_topology="ACTIVE_STANDBY"
        ), self._patch_intent(return_value=mock.sentinel.lb_intent):
            worker.create_load_balancer(LB_ID, "vip-subnet")
        strategy.pair_bootstrap.assert_not_called()
        strategy.bootstrap.assert_called_once()

    def test_external_bootstrap_collision_pushes_error_and_returns(self):
        """bootstrap() raising (EXT-04 cross-tenant collision rejected) pushes
        provisioning_status=ERROR and returns WITHOUT running the CRUD flow."""
        from octavia_lib.common import constants as lib_consts

        strategy = mock.MagicMock(name="strategy")
        strategy.bootstrap.side_effect = RuntimeError("EXT-04 collision")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(
            deployment_topology="external"
        ), self._patch_intent(
            return_value=mock.sentinel.lb_intent
        ), self._patch_status_pusher() as push:
            worker.create_load_balancer(LB_ID, "vip-subnet")
        push.assert_called_once()
        self.assertEqual(
            push.call_args.kwargs.get("provisioning_status"),
            lib_consts.ERROR,
        )
        # No half-created LB: the CRUD flow must not run after a bootstrap reject.
        worker._run_with_listener.assert_not_called()

    def test_external_intent_build_failure_pushes_error_and_returns(self):
        """from_octavia(lb) raising (intent build fails) pushes ERROR and returns
        without bootstrap or the CRUD flow (mirrors the amphora handling)."""
        from octavia_lib.common import constants as lib_consts

        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(
            deployment_topology="external"
        ), self._patch_intent(
            side_effect=ValueError("bad intent")
        ), self._patch_status_pusher() as push:
            worker.create_load_balancer(LB_ID, "vip-subnet")
        push.assert_called_once()
        self.assertEqual(
            push.call_args.kwargs.get("provisioning_status"),
            lib_consts.ERROR,
        )
        strategy.bootstrap.assert_not_called()
        worker._run_with_listener.assert_not_called()


class TestAmphoraPathUnchanged(_ExternalBootstrapBase):
    """Regression guard: the external branch must not alter the amphora path."""

    def test_amphora_style_still_uses_single_bootstrap(self):
        """amphora_style + SINGLE default still reaches the single bootstrap and
        runs the CRUD flow (existing behavior preserved)."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(
            deployment_topology="amphora_style", default_topology="SINGLE"
        ), self._patch_intent(return_value=mock.sentinel.lb_intent):
            worker.create_load_balancer(LB_ID, "vip-subnet")
        strategy.bootstrap.assert_called_once()
        strategy.pair_bootstrap.assert_not_called()
        worker._run_with_listener.assert_called_once()


if __name__ == "__main__":
    unittest.main()
