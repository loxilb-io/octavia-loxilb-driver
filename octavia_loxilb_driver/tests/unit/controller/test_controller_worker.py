"""Controller-worker dispatch unit tests — Phase 9 plan 02 (Wave 1), HA-AS-01.

Covers Task 2 of 09-02 (Pitfall 4 fix):

- create_load_balancer selects the A/S path on the PER-LB flavor topology
  (flavor.loadbalancer_topology), not the cloud-wide CONF.loxilb.default_topology.
- A SINGLE per-LB flavor wins over a global ACTIVE_STANDBY default.
- flavor=None falls back to CONF.loxilb.default_topology (regression).
- provider_driver.loadbalancer_create casts BOTH flavor and availability_zone
  (amphora v2/driver.py:150-158 benchmark).

The worker-layer tests import the REAL controller_worker (octavia/taskflow
runtime). Where that runtime is unavailable (local dev env without octavia's
base_taskflow — documented caveat, memory local-dev-env-missing-runtime-deps),
they skip cleanly, mirroring test_failover_dispatch.py. The provider-layer cast
test imports only provider_driver, which loads in the pure-python dev env.
"""
import unittest
from types import SimpleNamespace
from unittest import mock

# Install the octavia sys.modules stub (octavia/taskflow are not installed in the
# local dev env) BEFORE any attempt to import controller_worker, so the real
# worker is importable here and the worker-layer dispatch tests run rather than
# skip. Importing test_amphora_style triggers its module-level
# _install_octavia_stub(). Harmless when octavia IS installed (the stub installer
# is a no-op when 'octavia' is already in sys.modules).
from octavia_loxilb_driver.tests.unit.strategy import (  # noqa: F401
    test_amphora_style,
)

LB_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _load_real_worker():
    """Import the real controller_worker, or None if the runtime is missing."""
    try:
        from octavia_loxilb_driver.controller import controller_worker
    except Exception:  # pragma: no cover - env-dependent
        return None
    return controller_worker


class TestPerLbTopologyDispatch(unittest.TestCase):
    """create_load_balancer reads the per-LB flavor topology (Pitfall 4)."""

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
        # _repo_get returns the loaded LB; _run_with_listener is the flow runner.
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

    def _patch_conf(self, default_topology, deployment_topology="amphora_style"):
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

    def test_active_standby_flavor_selects_pair_path(self):
        """flavor.loadbalancer_topology=ACTIVE_STANDBY reaches the A/S path."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(default_topology="SINGLE"), mock.patch(
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer"
        ):
            worker.create_load_balancer(
                LB_ID,
                "vip-subnet",
                flavor={"loadbalancer_topology": "ACTIVE_STANDBY"},
            )
        # A/S path: the pair-bootstrap entry point is reached, NOT single bootstrap.
        strategy.pair_bootstrap.assert_called_once()
        strategy.bootstrap.assert_not_called()

    def test_single_flavor_wins_over_global_active_standby(self):
        """A SINGLE per-LB flavor wins even when the global default is A/S."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(default_topology="ACTIVE_STANDBY"), mock.patch(
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer"
        ):
            worker.create_load_balancer(
                LB_ID,
                "vip-subnet",
                flavor={"loadbalancer_topology": "SINGLE"},
            )
        strategy.bootstrap.assert_called_once()
        strategy.pair_bootstrap.assert_not_called()

    def test_flavor_none_falls_back_to_global_default(self):
        """flavor=None falls back to CONF.loxilb.default_topology (regression)."""
        strategy = mock.MagicMock(name="strategy")
        lb = self._make_lb()
        worker = self._make_worker(strategy, lb)
        with self._patch_conf(default_topology="SINGLE"), mock.patch(
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer"
        ):
            worker.create_load_balancer(LB_ID, "vip-subnet", flavor=None)
        # Global SINGLE default -> single bootstrap, never the pair path.
        strategy.bootstrap.assert_called_once()
        strategy.pair_bootstrap.assert_not_called()


class TestProviderCastsFlavorAndAz(unittest.TestCase):
    """provider_driver.loadbalancer_create casts BOTH flavor and availability_zone."""

    def _make_driver(self):
        from octavia_loxilb_driver.driver.provider_driver import (
            LoxiLBProviderDriver,
        )

        driver = object.__new__(LoxiLBProviderDriver)
        driver.metrics = mock.MagicMock()
        driver.client = mock.MagicMock(name="rpc_client")
        # 08-03 D-02: loadbalancer_create now threads
        # self.api_client.version_adapter into validate_loxilb_compatible.
        # The gate itself is stubbed in these tests; api_client only needs to
        # exist (None -> fail-closed) so the getattr at the call site resolves.
        driver.api_client = mock.MagicMock(name="api_client")
        return driver

    def _make_octavia_lb(self, flavor=None, availability_zone=None):
        """A minimal octavia-lib-shaped LB object the from_octavia adapter accepts."""
        from octavia_lib.api.drivers import data_models as dm

        lb = dm.LoadBalancer()
        lb.loadbalancer_id = LB_ID
        lb.project_id = "proj-1"
        lb.vip_address = "10.0.0.5"
        lb.flavor = flavor if flavor is not None else dm.Unset
        lb.availability_zone = (
            availability_zone if availability_zone is not None else dm.Unset
        )
        return lb

    def test_cast_includes_flavor_and_availability_zone(self):
        driver = self._make_driver()
        flavor = {"loadbalancer_topology": "ACTIVE_STANDBY"}
        az = {"compute_zone": "az1"}
        lb = self._make_octavia_lb(flavor=flavor, availability_zone=az)

        # validate_loxilb_compatible may reject; stub it so we exercise the cast.
        with mock.patch(
            "octavia_loxilb_driver.driver.provider_driver."
            "validate_loxilb_compatible"
        ):
            driver.loadbalancer_create(lb)

        driver.client.cast.assert_called_once()
        cast_kwargs = driver.client.cast.call_args.kwargs
        self.assertIn("flavor", cast_kwargs, f"cast kwargs: {cast_kwargs}")
        self.assertIn(
            "availability_zone", cast_kwargs, f"cast kwargs: {cast_kwargs}"
        )
        self.assertEqual(cast_kwargs["flavor"], flavor)
        self.assertEqual(cast_kwargs["availability_zone"], az)

    def test_cast_unset_flavor_az_become_none(self):
        """Unset flavor/availability_zone normalize to None on the cast."""
        driver = self._make_driver()
        lb = self._make_octavia_lb(flavor=None, availability_zone=None)

        with mock.patch(
            "octavia_loxilb_driver.driver.provider_driver."
            "validate_loxilb_compatible"
        ):
            driver.loadbalancer_create(lb)

        cast_kwargs = driver.client.cast.call_args.kwargs
        self.assertIsNone(cast_kwargs.get("flavor"))
        self.assertIsNone(cast_kwargs.get("availability_zone"))


class TestTopologyAwareFailoverDispatch(unittest.TestCase):
    """09-05 Task 3 (T-09-18): failover_load_balancer dispatches on the PER-LB
    topology — an ACTIVE_STANDBY LB routes to failover_pair (survivor preserved),
    a SINGLE LB routes to failover (single-VM rebuild). Routing an A/S LB to the
    single-VM failover() would destroy the survivor -> full outage.

    Imports the REAL controller_worker via the octavia sys.modules stub installed
    by test_amphora_style (octavia/taskflow not installed in the local dev env),
    so this is a real RED->GREEN pass/fail signal rather than a skip.
    """

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        # The octavia sys.modules stub is installed at module import time (see the
        # top-of-file ``import test_amphora_style``) so controller_worker is
        # importable locally and these tests run rather than skip.
        try:
            from octavia_loxilb_driver.controller import controller_worker
        except Exception:  # pragma: no cover - env-dependent
            self.skipTest("controller_worker not importable in this env")
        self.module = controller_worker

    def _make_worker(self, strategy):
        worker = self.module.LoxiLBControllerWorker.__new__(
            self.module.LoxiLBControllerWorker
        )
        worker._strategy = strategy
        worker._lb_repo = mock.MagicMock(name="lb_repo")
        return worker

    def test_active_standby_routes_to_failover_pair_not_failover(self):
        """An A/S LB calls failover_pair EXACTLY once and NEVER failover()."""
        strategy = mock.MagicMock(name="strategy")
        worker = self._make_worker(strategy)
        with mock.patch.object(
            worker, "_resolve_lb_topology", return_value="ACTIVE_STANDBY"
        ):
            worker.failover_load_balancer(LB_ID)
        strategy.failover_pair.assert_called_once_with(LB_ID)
        strategy.failover.assert_not_called()

    def test_single_routes_to_failover_not_failover_pair(self):
        """A SINGLE LB keeps the Phase-7 single-VM failover() path (regression)."""
        strategy = mock.MagicMock(name="strategy")
        worker = self._make_worker(strategy)
        with mock.patch.object(
            worker, "_resolve_lb_topology", return_value="SINGLE"
        ):
            worker.failover_load_balancer(LB_ID)
        strategy.failover.assert_called_once_with(LB_ID)
        strategy.failover_pair.assert_not_called()

    def test_per_lb_active_standby_wins_over_global_single_default(self):
        """Per-LB flavor ACTIVE_STANDBY wins even when CONF default is SINGLE
        (mirrors 09-02 Pitfall-4) — _resolve_lb_topology returns the per-LB value
        and the LB routes to failover_pair."""
        strategy = mock.MagicMock(name="strategy")
        lb = SimpleNamespace(id=LB_ID, flavor_id="flv-as")
        worker = self._make_worker(strategy)
        worker._repo_get = mock.MagicMock(return_value=lb)

        with mock.patch.object(
            self.module,
            "CONF",
            SimpleNamespace(loxilb=SimpleNamespace(default_topology="SINGLE")),
        ), mock.patch("octavia.db.api"), mock.patch(
            "octavia.db.repositories"
        ) as mock_repo_mod:
            mock_repo_mod.FlavorRepository.return_value.\
                get_flavor_metadata_dict.return_value = {
                    "loadbalancer_topology": "ACTIVE_STANDBY"
                }
            worker.failover_load_balancer(LB_ID)

        strategy.failover_pair.assert_called_once_with(LB_ID)
        strategy.failover.assert_not_called()

    def test_strategy_none_is_noop_neither_method_called(self):
        """No strategy -> EXT-03 logged no-op; neither failover method called."""
        worker = self._make_worker(None)
        # Must not raise; nothing to assert beyond no exception (None strategy).
        worker.failover_load_balancer(LB_ID)

    def test_resolve_lb_topology_falls_back_to_default_on_missing_flavor(self):
        """_resolve_lb_topology degrades to CONF default when the LB has no
        flavor (and to SINGLE when CONF is unreadable) — never mis-routes."""
        strategy = mock.MagicMock(name="strategy")
        lb = SimpleNamespace(id=LB_ID, flavor_id=None)
        worker = self._make_worker(strategy)
        worker._repo_get = mock.MagicMock(return_value=lb)
        with mock.patch.object(
            self.module,
            "CONF",
            SimpleNamespace(
                loxilb=SimpleNamespace(default_topology="ACTIVE_STANDBY")
            ),
        ):
            topo = worker._resolve_lb_topology(LB_ID)
        self.assertEqual(topo, "ACTIVE_STANDBY")


class TestDeleteLoadBalancerTeardownRouting(unittest.TestCase):
    """T-09-16: delete_load_balancer routes the VM teardown on the PER-LB
    topology (the same _resolve_lb_topology helper failover uses, NOT
    CONF.loxilb.default_topology):

    - ACTIVE_STANDBY -> strategy.pair_teardown (deletes BOTH pair VMs + shared
      VIP + the loxilb-as-{lb_id} anti-affinity server group; the single-node
      teardown() leaves the group behind, failing drv-zero-leak-assert CHECK 4).
    - SINGLE -> strategy.teardown (single-VM teardown; unchanged behavior).
    - The teardown call is best-effort: an exception in pair_teardown/teardown
      is logged and never propagates out of delete_load_balancer.

    Imports the REAL controller_worker via the octavia sys.modules stub installed
    by test_amphora_style (octavia/taskflow not installed in the local dev env),
    so this is a real RED->GREEN pass/fail signal rather than a skip.
    """

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        try:
            from octavia_loxilb_driver.controller import controller_worker
        except Exception:  # pragma: no cover - env-dependent
            self.skipTest("controller_worker not importable in this env")
        self.module = controller_worker

    def _make_worker(self, strategy):
        """Bypass __init__ and stub the seams delete_load_balancer reads before
        the teardown block so the flow part is inert."""
        worker = self.module.LoxiLBControllerWorker.__new__(
            self.module.LoxiLBControllerWorker
        )
        worker._strategy = strategy
        worker._lb_repo = mock.MagicMock(name="lb_repo")
        # A loaded LB with a vip.port_id (read into the teardown carrier),
        # empty cascade children, and a status so the `lb is None` early
        # return is skipped.
        lb = SimpleNamespace(
            id=LB_ID,
            vip=SimpleNamespace(port_id="port-1"),
            listeners=[],
            pools=[],
            provisioning_status="PENDING_DELETE",
        )
        worker._repo_get = mock.MagicMock(return_value=lb)
        worker._repo_update = mock.MagicMock()
        worker._run_with_listener = mock.MagicMock()  # no taskflow / DB
        worker._lb_flows = mock.MagicMock()
        return worker

    def _patch_amphora_conf(self):
        """deployment_topology=amphora_style so the teardown block engages."""
        return mock.patch.object(
            self.module,
            "CONF",
            SimpleNamespace(
                loxilb=SimpleNamespace(deployment_topology="amphora_style")
            ),
        )

    def test_active_standby_routes_to_pair_teardown_not_teardown(self):
        """An A/S delete calls pair_teardown EXACTLY once and NEVER teardown()."""
        strategy = mock.MagicMock(name="strategy")
        worker = self._make_worker(strategy)
        with self._patch_amphora_conf(), mock.patch.object(
            worker, "_resolve_lb_topology", return_value="ACTIVE_STANDBY"
        ):
            worker.delete_load_balancer(LB_ID, cascade=True)
        strategy.pair_teardown.assert_called_once()
        strategy.teardown.assert_not_called()
        # The carrier passed to pair_teardown exposes id + vip_port_id.
        carrier = strategy.pair_teardown.call_args[0][0]
        self.assertEqual(carrier.id, LB_ID)
        self.assertEqual(carrier.vip_port_id, "port-1")

    def test_single_routes_to_teardown_not_pair_teardown(self):
        """A SINGLE delete keeps the single-VM teardown() path (unchanged)."""
        strategy = mock.MagicMock(name="strategy")
        worker = self._make_worker(strategy)
        with self._patch_amphora_conf(), mock.patch.object(
            worker, "_resolve_lb_topology", return_value="SINGLE"
        ):
            worker.delete_load_balancer(LB_ID, cascade=True)
        strategy.teardown.assert_called_once()
        strategy.pair_teardown.assert_not_called()

    def test_pair_teardown_failure_does_not_propagate(self):
        """Best-effort: a raising pair_teardown is logged, never bubbles out."""
        strategy = mock.MagicMock(name="strategy")
        strategy.pair_teardown.side_effect = RuntimeError("boom")
        worker = self._make_worker(strategy)
        with self._patch_amphora_conf(), mock.patch.object(
            worker, "_resolve_lb_topology", return_value="ACTIVE_STANDBY"
        ):
            # Must not raise despite pair_teardown blowing up.
            worker.delete_load_balancer(LB_ID, cascade=True)
        strategy.pair_teardown.assert_called_once()


class TestAttachFlavorMetadata(unittest.TestCase):
    """Defect A: _attach_flavor_metadata expands the LB's flavor_id -> the
    per-LB flavor metadata dict and sets it on load_balancer.flavor so every
    sub-driver's isinstance(dict) vip_mode guard resolves the per-LB override.

    DB access stays in the controller-worker; on no flavor_id / unreadable
    profile / DB error (incl. NoResultFound) it degrades to {} and NEVER raises.
    octavia is not installed locally, so FlavorRepository + db_apis.get_session
    are patched (matching the plan) rather than hitting a real DB.
    """

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        self.module = _load_real_worker()
        if self.module is None:
            self.skipTest(
                "controller_worker not importable in this env "
                "(octavia/taskflow runtime required)"
            )

    def _worker(self):
        return self.module.LoxiLBControllerWorker.__new__(
            self.module.LoxiLBControllerWorker
        )

    def _patch_db(self):
        """Patch the DB seams the helper opens (works whether octavia is the
        sys.modules stub or a real install with no DB configured)."""
        session_cm = mock.patch("octavia.db.api.get_session", create=True)
        repo_cls = mock.patch(
            "octavia.db.repositories.FlavorRepository", create=True
        )
        gs = session_cm.start()
        fr = repo_cls.start()
        gs.return_value.__enter__.return_value = mock.MagicMock(name="session")
        return fr

    def test_flavor_id_expands_to_metadata_dict(self):
        """flavor_id + metadata {"vip_mode":"bgp"} -> lb.flavor == that dict; returns lb."""
        worker = self._worker()
        lb = SimpleNamespace(id="lb-1", flavor_id="fl-1", flavor=None)
        fr = self._patch_db()
        fr.return_value.get_flavor_metadata_dict.return_value = {"vip_mode": "bgp"}

        result = worker._attach_flavor_metadata(lb)

        self.assertEqual(lb.flavor, {"vip_mode": "bgp"})
        self.assertIs(result, lb)

    def test_absent_flavor_id_yields_empty_dict_no_db_call(self):
        """No flavor_id -> lb.flavor == {} and the FlavorRepository is never built."""
        worker = self._worker()
        lb = SimpleNamespace(id="lb-1", flavor_id=None, flavor=None)
        fr = self._patch_db()

        result = worker._attach_flavor_metadata(lb)

        self.assertEqual(lb.flavor, {})
        fr.assert_not_called()
        self.assertIs(result, lb)

    def test_no_result_found_yields_empty_dict_never_raises(self):
        """Unknown flavor -> get_flavor_metadata_dict raises NoResultFound ->
        lb.flavor == {} and the helper NEVER raises."""
        from sqlalchemy.orm.exc import NoResultFound

        worker = self._worker()
        lb = SimpleNamespace(id="lb-1", flavor_id="fl-unknown", flavor=None)
        fr = self._patch_db()
        fr.return_value.get_flavor_metadata_dict.side_effect = NoResultFound()

        result = worker._attach_flavor_metadata(lb)  # must not raise

        self.assertEqual(lb.flavor, {})
        self.assertIs(result, lb)

    def test_none_load_balancer_returns_none(self):
        """Guard: _attach_flavor_metadata(None) is None."""
        worker = self._worker()
        self.assertIsNone(worker._attach_flavor_metadata(None))


if __name__ == "__main__":
    unittest.main()
