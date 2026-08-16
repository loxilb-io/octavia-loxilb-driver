"""AmphoraStyleStrategy unit tests — Plans 04-04a / 04-04b.

Covers AMPH-01, AMPH-02, AMPH-03, AMPH-04, VIP-02, RUNTIME-09, B3/W3 fixes.

Tests filled in for 04-04a (get_sub_drivers, bootstrap, teardown, heartbeat) and
04-04b (failover). The five failover tests below are **implemented** (not
placeholders): they assert teardown-before-bootstrap, DB-replay from the Octavia
DB, the terminal ACTIVE push on success, a single ERROR push on failure (no
double-push), and that failover is explicit-only (no auto-trigger).
"""
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Provide a stub octavia.common.base_taskflow in sys.modules so that the
# lazy ``from octavia.common import base_taskflow as _btf`` inside bootstrap /
# teardown does not fail in the local dev environment where octavia is not
# installed (known limitation — see MEMORY.md "local dev env missing runtime
# deps").
# ---------------------------------------------------------------------------

def _make_stub(name):
    """Create and register a ModuleType stub in sys.modules, return it."""
    m = types.ModuleType(name)
    sys.modules[name] = m
    return m


def _install_octavia_stub():
    """Install minimal octavia stub in sys.modules if octavia is not present.

    Covers: octavia.common.base_taskflow, octavia.common.constants,
    octavia.db.api, octavia.db.repositories — used by amphora_style.failover
    (lazy imports) and by controller_worker (module-level imports).

    Also installs octavia.controller.worker.v{1,2}.{tasks,flows}.* stubs that
    the flow modules import so that controller_worker can be imported in the
    local dev environment where octavia is not installed.
    """
    if "octavia" in sys.modules:
        return  # already installed

    octavia_mod = _make_stub("octavia")
    octavia_common = _make_stub("octavia.common")
    octavia_mod.common = octavia_common

    # base_taskflow stub — BaseTaskFlowEngine must be a real class (not a MagicMock
    # instance) because controller_worker.py uses it as a base class in the class
    # definition: ``class LoxiLBControllerWorker(base_taskflow.BaseTaskFlowEngine)``.
    btf_mod = _make_stub("octavia.common.base_taskflow")

    class _BaseTaskFlowEngineStub:
        """Minimal stub for octavia.common.base_taskflow.BaseTaskFlowEngine."""

        def taskflow_load(self, flow, store=None):
            return MagicMock()

    btf_mod.BaseTaskFlowEngine = _BaseTaskFlowEngineStub
    octavia_common.base_taskflow = btf_mod

    # constants stub
    consts_mod = _make_stub("octavia.common.constants")
    for attr in [
        "LOADBALANCER", "FLAVOR", "VIP_SUBNET_ID", "LISTENER", "LISTENERS",
        "POOL", "POOLS", "MEMBER", "HEALTH_MON", "L7POLICY", "L7RULE",
        "UPDATE_DICT", "ERROR", "PENDING_UPDATE", "ACTIVE", "ONLINE", "OFFLINE",
        "DELETED", "RPC_NAMESPACE_CONTROLLER_AGENT",
    ]:
        setattr(consts_mod, attr, attr.lower())
    octavia_common.constants = consts_mod

    # other octavia.common submodule stubs
    for sub in ("exceptions", "rpc", "service"):
        m = _make_stub(f"octavia.common.{sub}")
        setattr(octavia_common, sub, m)

    # octavia.db stubs
    octavia_db = _make_stub("octavia.db")
    octavia_mod.db = octavia_db
    db_api = _make_stub("octavia.db.api")
    db_api.get_session = MagicMock(return_value=MagicMock())
    db_repos = _make_stub("octavia.db.repositories")
    for cls in [
        "LoadBalancerRepository", "ListenerRepository", "PoolRepository",
        "MemberRepository", "HealthMonitorRepository",
        "L7PolicyRepository", "L7RuleRepository",
    ]:
        setattr(db_repos, cls, MagicMock)
    octavia_db.api = db_api
    octavia_db.repositories = db_repos

    # octavia.api.drivers.utils stub — failover() (OPTION A, debug:
    # failover-db-orm-field-mismatch) lazily imports
    # ``octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer`` to
    # convert the server DB-ORM LoadBalancer into an octavia-lib provider object.
    # Individual tests patch this attribute with their own faithful conversion;
    # the stub just makes the import resolvable in the local dev env.
    octavia_api = _make_stub("octavia.api")
    octavia_mod.api = octavia_api
    octavia_api_drivers = _make_stub("octavia.api.drivers")
    octavia_api.drivers = octavia_api_drivers
    driver_utils_mod = _make_stub("octavia.api.drivers.utils")
    driver_utils_mod.db_loadbalancer_to_provider_loadbalancer = MagicMock()
    octavia_api_drivers.utils = driver_utils_mod

    # octavia.controller hierarchy — needed by flow modules at import time.
    oc = _make_stub("octavia.controller")
    octavia_mod.controller = oc
    ocw = _make_stub("octavia.controller.worker")
    oc.worker = ocw
    for ver in ("v1", "v2"):
        ocwv = _make_stub(f"octavia.controller.worker.{ver}")
        setattr(ocw, ver, ocwv)
        for domain in ("tasks", "flows"):
            ocwvd = _make_stub(f"octavia.controller.worker.{ver}.{domain}")
            setattr(ocwv, domain, ocwvd)
            for leaf in (
                "lifecycle_tasks", "amphora_driver_tasks", "compute_tasks",
                "database_tasks", "model_tasks", "network_tasks", "cert_tasks",
                "load_balancer_flows", "listener_flows", "pool_flows",
                "member_flows", "health_monitor_flows",
            ):
                leaf_mod = _make_stub(
                    f"octavia.controller.worker.{ver}.{domain}.{leaf}"
                )
                setattr(ocwvd, leaf, leaf_mod)


_install_octavia_stub()


class TestAmphoraStyleStrategy(unittest.TestCase):
    """Unit tests for AmphoraStyleStrategy — 04-04a (bootstrap/teardown/heartbeat)."""

    def _make_strategy(self, vip_mode="l2_aap"):
        """Create a strategy instance with mock sub-driver dependencies patched."""
        # Patch all five sub-driver module imports so their classes never try to
        # call get_sdk_connection() at import time.
        sub_driver_patches = [
            patch("octavia_loxilb_driver.strategy.amphora_style.loadbalancer_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.listener_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.pool_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.member_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.healthmonitor_driver"),
        ]
        for p in sub_driver_patches:
            p.start()
            self.addCleanup(p.stop)

        # failover Step-3 (debug: failover-db-orm-field-mismatch cascade #2)
        # rebinds each sub-driver's api_client to the per-LB loxilb VM endpoint
        # via loxilb_tasks._vm_api_client(loadbalancer), which otherwise makes a
        # REAL openstack SDK call (get_sdk_connection -> get_loxilb_server_ip)
        # and hangs the unit run. Patch it to a harmless MagicMock so the replay
        # logic is exercised without touching the network.
        vm_client_patch = patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._vm_api_client",
            return_value=MagicMock(),
        )
        vm_client_patch.start()
        self.addCleanup(vm_client_patch.stop)

        self.api_client = MagicMock()
        self.api_client.endpoints = ["http://original:11111"]
        self.resource_mapper = MagicMock()
        self.config = MagicMock()
        self.config.vip_mode = vip_mode
        self.config.vm_boot_timeout = 10
        self.config.health_poll_interval = 1
        self.config.api_use_ssl = False
        self.config.api_port = 11111
        self.config.image_id = "test-image-id"
        self.config.flavor_id = "test-flavor"

        from octavia_loxilb_driver.strategy.amphora_style import AmphoraStyleStrategy

        strategy = AmphoraStyleStrategy(
            api_client=self.api_client,
            resource_mapper=self.resource_mapper,
            config=self.config,
        )
        return strategy

    def _make_intent(self, lb_id="lb-1234"):
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_subnet_id = "subnet-abc"
        intent.vip_port_id = "port-xyz"
        intent.vip_address = "10.0.0.1"
        intent.project_id = "project-aaa"
        return intent

    def _make_mock_engine(self):
        """Create a fresh mock engine and configure sys.modules stub to return it.

        Keeps BaseTaskFlowEngine as a real class (required for controller_worker's
        class definition: ``class LoxiLBControllerWorker(BaseTaskFlowEngine)``).
        The class's taskflow_load is patched to return the mock engine.
        """
        mock_engine = MagicMock()
        btf_stub = sys.modules.get("octavia.common.base_taskflow")
        if btf_stub:
            # Use a real class so controller_worker can inherit from it.
            # taskflow_load is patched to return mock_engine for flow execution tests.
            class _BtfStub:
                def taskflow_load(self, flow, store=None):
                    return mock_engine

            btf_stub.BaseTaskFlowEngine = _BtfStub
        return mock_engine

    # ------------------------------------------------------------------
    # Test 1 (AMPH-01): get_sub_drivers returns SubDrivers — no NotImplementedError
    # ------------------------------------------------------------------

    def test_get_sub_drivers_no_not_implemented(self):
        """AMPH-01: get_sub_drivers() must return SubDrivers without raising."""
        strategy = self._make_strategy()
        drivers = strategy.get_sub_drivers()
        # SubDrivers is a NamedTuple with lb, listener, pool, member, healthmonitor
        self.assertIsNotNone(drivers.lb)
        self.assertIsNotNone(drivers.listener)
        self.assertIsNotNone(drivers.pool)
        self.assertIsNotNone(drivers.member)
        self.assertIsNotNone(drivers.healthmonitor)

    # ------------------------------------------------------------------
    # Test 2 (AMPH-01/D-07): bootstrap with vip_mode='l2_aap' runs full flow
    # ------------------------------------------------------------------

    def test_bootstrap_l2_aap_flow(self):
        """AMPH-01/D-07: bootstrap l2_aap mode builds flow with LoxiLBPlugVIPPort."""
        strategy = self._make_strategy(vip_mode="l2_aap")
        intent = self._make_intent()

        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ) as mock_plug_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ):
            mock_lf.Flow.return_value = mock_flow

            strategy.bootstrap(intent)

            # Flow must be created and engine.run() called
            mock_lf.Flow.assert_called_once_with("amphora-bootstrap")
            mock_engine.run.assert_called_once()
            # LoxiLBPlugVIPPort must be added for l2_aap
            mock_plug_cls.assert_called_once()

    # ------------------------------------------------------------------
    # Test 3 (VIP-01/Pitfall 3): bootstrap with vip_mode='bgp' skips PlugVIPPort
    # ------------------------------------------------------------------

    def test_bootstrap_bgp_no_aap(self):
        """VIP-01/Pitfall3: bootstrap bgp mode must NOT add LoxiLBPlugVIPPort."""
        strategy = self._make_strategy(vip_mode="bgp")
        strategy._config.vip_mode = "bgp"
        intent = self._make_intent()

        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ) as mock_plug_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ):
            mock_lf.Flow.return_value = mock_flow

            strategy.bootstrap(intent)

            mock_engine.run.assert_called_once()
            # LoxiLBPlugVIPPort must NOT be instantiated for bgp mode
            mock_plug_cls.assert_not_called()

    # ------------------------------------------------------------------
    # Test 4 (Pitfall 1/B3): LoxiLBHealthPoll.revert() is a no-op (double-delete
    #   prevention); bootstrap propagates exception and pushes ERROR
    # ------------------------------------------------------------------

    def test_bootstrap_revert_on_failure(self):
        """Pitfall1/B3: engine.run() failure -> status_pusher called; no double-delete.

        Validates that LoxiLBHealthPoll.revert() is a no-op by directly calling
        it and asserting no LoxiLBComputeDelete is constructed or called.
        """
        from octavia_loxilb_driver.strategy.amphora_style import LoxiLBHealthPoll

        mock_api_client = MagicMock()
        mock_config = MagicMock()
        health_poll = LoxiLBHealthPoll(api_client=mock_api_client, config=mock_config)

        # Calling revert() must be a no-op — it must NOT call LoxiLBComputeDelete.
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeDelete"
        ) as mock_compute_delete:
            result = health_poll.revert(result=None, lb_id="lb-1")
            self.assertIsNone(result)
            mock_compute_delete.assert_not_called()

        # Now verify bootstrap propagates exception and pushes ERROR (D-15).
        strategy = self._make_strategy(vip_mode="l2_aap")
        intent = self._make_intent()

        mock_engine = self._make_mock_engine()
        mock_engine.run.side_effect = RuntimeError("simulated flow failure")
        mock_flow = MagicMock()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher:
            mock_lf.Flow.return_value = mock_flow

            with self.assertRaises(RuntimeError):
                strategy.bootstrap(intent)

            # D-15: ERROR status must be pushed when bootstrap raises.
            mock_pusher.push_lb_status.assert_called_once()
            call_kwargs = mock_pusher.push_lb_status.call_args
            self.assertIn("ERROR", str(call_kwargs))

    # ------------------------------------------------------------------
    # Test 5 (AMPH-03/D-09): health poll timeout pushes ERROR
    # ------------------------------------------------------------------

    def test_health_poll_timeout_raises_without_push(self):
        """CR-02 fix / AMPH-03/D-09: LoxiLBHealthPoll.execute() raises on timeout
        but does NOT push ERROR — bootstrap()'s outer handler is the single ERROR
        push point (D-15). Double-push was the CR-02 defect.

        DEF-09-01: execute() resolves the VM mgmt IP and builds a fresh probe
        client (the bootstrap api_client targets localhost where nothing listens
        in amphora_style). Patch the SDK resolution + LoxiLBAPIClient so the
        probe client's health_check drives the poll; pass the now-required
        ``loxilb_server`` arg.
        """
        from octavia_loxilb_driver.strategy.amphora_style import LoxiLBHealthPoll

        mock_api_client = MagicMock()
        mock_config = MagicMock()
        mock_config.vm_boot_timeout = 0  # immediate timeout for test speed
        mock_config.health_poll_interval = 1
        mock_config.api_use_ssl = False
        mock_config.api_port = 11111

        health_poll = LoxiLBHealthPoll(
            api_client=mock_api_client, config=mock_config
        )

        mock_probe_client = MagicMock()
        mock_probe_client.health_check.return_value = False  # always unhealthy

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher, patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_sdk_connection",
            return_value=MagicMock(),
        ), patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_loxilb_server_ip",
            return_value="192.168.10.5",
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient",
            return_value=mock_probe_client,
        ):
            with self.assertRaises(Exception):
                health_poll.execute(lb_id="lb-timeout", loxilb_server=MagicMock())

            # CR-02 fix: the inner poll must NOT push status.
            # bootstrap()'s outer except handler is the canonical ERROR push
            # point.  Pushing here caused a double ERROR push on every
            # health-poll timeout.
            mock_pusher.push_lb_status.assert_not_called()

    # ------------------------------------------------------------------
    # Test 6 (AMPH-03): health poll success — no ERROR push
    # ------------------------------------------------------------------

    def test_health_poll_success(self):
        """AMPH-03: LoxiLBHealthPoll.execute() does NOT push ERROR when healthy.

        DEF-09-01: ``execute()`` gained a required ``loxilb_server`` param and
        resolves the VM mgmt IP via a fresh probe client. Patch the SDK lookup +
        LoxiLBAPIClient so the probe client reports healthy and pass the new arg.
        """
        from octavia_loxilb_driver.strategy.amphora_style import LoxiLBHealthPoll

        mock_api_client = MagicMock()
        mock_config = MagicMock()
        mock_config.vm_boot_timeout = 30
        mock_config.health_poll_interval = 1
        mock_config.api_use_ssl = False
        mock_config.api_port = 11111

        health_poll = LoxiLBHealthPoll(
            api_client=mock_api_client, config=mock_config
        )

        mock_probe_client = MagicMock()
        mock_probe_client.health_check.return_value = True  # immediately healthy

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher, patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_sdk_connection",
            return_value=MagicMock(),
        ), patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_loxilb_server_ip",
            return_value="192.168.10.5",
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient",
            return_value=mock_probe_client,
        ):
            # Should not raise
            health_poll.execute(lb_id="lb-healthy", loxilb_server=MagicMock())
            mock_pusher.push_lb_status.assert_not_called()

    def test_health_poll_uses_per_node_server_ip_not_by_name(self):
        """WR-03: each per-node poll resolves ITS OWN VM's IP from the passed
        loxilb_server object — NOT the shared by-name lookup (which would return
        the first node for both polls, leaving node 1 unverified)."""
        from octavia_loxilb_driver.strategy.amphora_style import LoxiLBHealthPoll

        mock_config = MagicMock()
        mock_config.vm_boot_timeout = 30
        mock_config.health_poll_interval = 1
        mock_config.api_use_ssl = False
        mock_config.api_port = 11111

        health_poll = LoxiLBHealthPoll(
            api_client=MagicMock(), config=mock_config
        )

        node1_server = MagicMock()  # the SECOND node's server object
        mock_probe_client = MagicMock()
        mock_probe_client.health_check.return_value = True

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ), patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_sdk_connection",
            return_value=MagicMock(),
        ), patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_server_ip",
            return_value="10.0.0.71",  # node-1's own IP, from its server object
        ) as mock_get_server_ip, patch(
            "octavia_loxilb_driver.common.openstack_sdk_utils.get_loxilb_server_ip",
        ) as mock_by_name, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient",
            return_value=mock_probe_client,
        ) as mock_client_cls:
            health_poll.execute(lb_id="lb-pair", loxilb_server=node1_server)

            # The per-node server object drove the IP resolution...
            mock_get_server_ip.assert_called_with(node1_server)
            # ...and the shared by-name lookup was NOT used (would pick node 0).
            mock_by_name.assert_not_called()
            # CR-01: the probe targeted node-1's own endpoint, scoped AT
            # construction via endpoints_override (no localhost:11111 probe first).
            eps_arg = mock_client_cls.call_args.kwargs["endpoints_override"]
            self.assertIn("http://10.0.0.71:11111", eps_arg)

    # ------------------------------------------------------------------
    # Test 7 (AMPH-01): teardown runs LoxiLBComputeDelete + LoxiLBDeallocateVIP
    # ------------------------------------------------------------------

    def test_teardown_runs_flow(self):
        """AMPH-01: teardown builds flow with ComputeDelete + DeallocateVIP."""
        strategy = self._make_strategy()
        intent = self._make_intent()

        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeDelete"
        ) as mock_del_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBDeallocateVIP"
        ) as mock_dealloc_cls:
            mock_lf.Flow.return_value = mock_flow

            strategy.teardown(intent, cascade=True)

            mock_lf.Flow.assert_called_once_with("amphora-teardown")
            mock_engine.run.assert_called_once()
            mock_del_cls.assert_called_once()
            mock_dealloc_cls.assert_called_once()

    # ------------------------------------------------------------------
    # Test 8 (RUNTIME-09/W3): heartbeat constructs fresh LoxiLBAPIClient at VM IP;
    #   does NOT mutate self._api_client.endpoints; returns ONLINE on success
    # ------------------------------------------------------------------

    def test_heartbeat_returns_online(self):
        """RUNTIME-09/W3/CR-04: heartbeat uses a SINGLE get_loxilb_server_ip call;
        constructs fresh LoxiLBAPIClient at VM IP; returns ONLINE.

        CR-04 fix: the prior code made TWO Nova calls per heartbeat (first a
        get_loxilb_server_by_lb_id to check VM existence, then get_loxilb_server_ip
        to resolve the IP). This was a redundant double-fetch with a TOCTOU race.
        After the fix, only get_loxilb_server_ip is called.
        """
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-heart")

        # Stash the original api_client endpoints reference.
        original_endpoints = strategy._api_client.endpoints

        mock_probe_client = MagicMock()
        mock_probe_client.health_check.return_value = True

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ) as mock_client_cls:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            # CR-04 fix: only get_loxilb_server_ip is called — no separate
            # get_loxilb_server_by_lb_id.
            mock_sdk.get_loxilb_server_ip.return_value = "192.168.10.5"
            mock_client_cls.return_value = mock_probe_client
            mock_probe_client._parse_endpoints.return_value = [
                {"url": "http://192.168.10.5:11111", "host": "192.168.10.5"}
            ]

            result = strategy.heartbeat(intent)

        self.assertEqual(result, "ONLINE")

        # W3 fix: shared api_client.endpoints must NOT be mutated.
        self.assertEqual(strategy._api_client.endpoints, original_endpoints)

        # Fresh LoxiLBAPIClient must have been constructed (not reusing shared one).
        mock_client_cls.assert_called_once()

        # CR-04 fix: get_loxilb_server_by_lb_id must NOT be called (redundant).
        mock_sdk.get_loxilb_server_by_lb_id.assert_not_called()

    # ------------------------------------------------------------------
    # Test 9 (W3 fix): heartbeat returns OFFLINE when VM not found
    # ------------------------------------------------------------------

    def test_heartbeat_returns_offline_no_vm(self):
        """CR-04/W3: heartbeat returns OFFLINE when get_loxilb_server_ip returns None.

        CR-04 fix: OFFLINE is now triggered by get_loxilb_server_ip returning None
        (which covers both "VM not found" and "VM found but no IP") — not by a
        separate get_loxilb_server_by_lb_id returning None.
        """
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-gone")

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ) as mock_client_cls:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = None  # no IP = OFFLINE

            result = strategy.heartbeat(intent)

        self.assertEqual(result, "OFFLINE")
        # No LoxiLBAPIClient should be constructed when VM/IP is not found.
        mock_client_cls.assert_not_called()
        # CR-04 fix: get_loxilb_server_by_lb_id must NOT be called (redundant).
        mock_sdk.get_loxilb_server_by_lb_id.assert_not_called()

    # ------------------------------------------------------------------
    # list_live_lb_ids — Bug #46 (heartbeat enumeration)
    # ------------------------------------------------------------------

    def test_list_live_lb_ids_returns_vm_lb_ids(self):
        """#46: list_live_lb_ids delegates to openstack_sdk_utils to enumerate
        the bare lb_ids of live loxilb-{lb_id} VMs."""
        strategy = self._make_strategy()
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.list_loxilb_server_lb_ids.return_value = {"lb-1", "lb-2"}
            result = strategy.list_live_lb_ids()
        self.assertEqual(result, {"lb-1", "lb-2"})

    def test_list_live_lb_ids_returns_empty_on_failure(self):
        """#46 isolation: a Nova/SDK failure degrades to an empty set so the
        heartbeat cycle does not crash."""
        strategy = self._make_strategy()
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.get_sdk_connection.side_effect = RuntimeError("no cloud")
            result = strategy.list_live_lb_ids()
        self.assertEqual(result, set())

    # ------------------------------------------------------------------
    # Failover tests — Plan 04-04b (AMPH-04 / D-13 / D-14 / D-15 / RUNTIME-10)
    # ------------------------------------------------------------------

    def test_failover_db_replay_pushes_active(self):
        """AMPH-04/D-13/B6: failover loads the full LB tree from Octavia DB via
        repo.LoadBalancerRepository().get(session, id=lb_id), converts the
        server DB-ORM LB to an octavia-lib provider LB (OPTION A), and calls each
        sub-driver create with the REAL create-path arity to replay
        listener/pool/member/HM (NOT list_all_lb_mappings).

        debug: failover-db-orm-field-mismatch — the replay iterates the CONVERTED
        ``provider_lb`` children (octavia-lib names: default_pool / healthmonitor /
        member.address) and calls:
            listener.create(listener, provider_lb)
            pool.create(pool, listener_metadata=listener,
                        loadbalancer_metadata=provider_lb)
            member.create(member, pool, provider_lb)
            healthmonitor.create(hm, members=..., service_proto=...)
        """
        strategy = self._make_strategy()
        lb_id = "lb-failover-1"

        # The raw server DB-ORM object the repository returns.
        mock_db_lb = MagicMock()
        mock_db_lb.id = lb_id

        # The octavia-lib provider LB that db_loadbalancer_to_provider_loadbalancer
        # returns — octavia-lib field names (default_pool / healthmonitor /
        # member.address). This is the tree Step 3 must iterate.
        mock_hm = MagicMock()
        mock_member = MagicMock()
        mock_member.address = "10.0.0.46"
        mock_pool = MagicMock()
        mock_pool.members = [mock_member]
        mock_pool.healthmonitor = mock_hm
        mock_pool.protocol = "TCP"
        mock_listener = MagicMock()
        mock_listener.default_pool = mock_pool
        mock_provider_lb = MagicMock()
        mock_provider_lb.id = lb_id
        mock_provider_lb.vip_subnet_id = "subnet-abc"
        mock_provider_lb.project_id = "project-123"
        mock_provider_lb.listeners = [mock_listener]

        mock_intent = MagicMock()
        mock_intent.id = lb_id
        mock_intent.vip_subnet_id = "subnet-abc"
        mock_intent.project_id = "project-123"

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=mock_provider_lb,
        ) as mock_convert, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ):
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_db_lb
            mock_lb_cls.from_octavia.return_value = mock_intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = None  # no old VM
            # Mock bootstrap so it doesn't hit oslo.config
            strategy.bootstrap = MagicMock()

            strategy.failover(lb_id)

            # DB repo must have been called with lb_id
            mock_repo_mod.LoadBalancerRepository.return_value.get.assert_called()
            call_kwargs = mock_repo_mod.LoadBalancerRepository.return_value.get.call_args
            assert lb_id in str(call_kwargs)

            # OPTION A: the server->lib conversion util must be called with the
            # raw DB-ORM object, and the intent built from its provider result.
            mock_convert.assert_called_once_with(mock_db_lb)
            mock_lb_cls.from_octavia.assert_called_once_with(mock_provider_lb)

            # sub-drivers must replay child resources with the REAL arity
            # (debug: failover-db-orm-field-mismatch).
            strategy.listener_driver.create.assert_called_once_with(
                mock_listener, mock_provider_lb
            )
            strategy.pool_driver.create.assert_called_once_with(
                mock_pool,
                listener_metadata=mock_listener,
                loadbalancer_metadata=mock_provider_lb,
            )
            strategy.member_driver.create.assert_called_once_with(
                mock_member, mock_pool, mock_provider_lb
            )
            # HM is called with members + service_proto kwargs (create-path shape)
            strategy.healthmonitor_driver.create.assert_called_once()
            hm_args, hm_kwargs = strategy.healthmonitor_driver.create.call_args
            assert hm_args[0] is mock_hm
            assert "members" in hm_kwargs
            assert "service_proto" in hm_kwargs


    # ------------------------------------------------------------------
    # REGRESSION (debug: failover-db-orm-field-mismatch) — the LIVE bug the
    # five mocked tests above could NOT catch because they patch the whole
    # ``LoadBalancer`` class and assert the OLD broken contract
    # (model_validate(lb) + single-arg sub-driver calls).
    #
    # On live c5.metal the failover path loads an *Octavia server DB-ORM*
    # LoadBalancer whose ``to_dict(recurse=True)`` emits the SERVER field names
    # (nested ``vip.ip_address``, member ``ip_address``/``enabled``) — NOT the
    # octavia-lib provider names the intent schema requires (flat ``vip_address``,
    # member ``address``/``admin_state_up``).  ``LoadBalancer.model_validate(lb)``
    # therefore raised pydantic ValidationError:
    #   vip_address  Field required
    #   listeners.0.default_pool.members.0.address  Field required
    #
    # This test exercises the REAL conversion (no LoadBalancer mock) against a
    # faithful DB-ORM-shaped fake, so it is RED while failover uses raw
    # ``model_validate`` and GREEN once the conversion yields lib-shaped objects.
    # ------------------------------------------------------------------

    @staticmethod
    def _make_db_orm_lb(lb_id="lb-orm-1"):
        """A fake Octavia *server DB-ORM* LoadBalancer.

        Faithful to ``octavia.common.data_models.*``: nested ``vip`` mapping,
        member ``ip_address``/``enabled`` (SERVER names) — exactly the shape
        that crashed raw ``model_validate(lb)`` live. This is the object the
        repository returns and that OPTION A hands to
        ``db_loadbalancer_to_provider_loadbalancer``.
        """

        class _OrmObj:
            def __init__(self, d):
                self._d = d
                for k, v in d.items():
                    setattr(self, k, v)

            def to_dict(self, recurse=True, render_unsets=False, **_):
                return self._d

        member = _OrmObj(
            {
                "member_id": "m-1",
                "project_id": "proj-1",
                "pool_id": "p-1",
                "ip_address": "10.0.0.46",  # SERVER name
                "protocol_port": 80,
                "weight": 1,
                "enabled": True,  # SERVER name
            }
        )
        pool = _OrmObj(
            {
                "pool_id": "p-1",
                "project_id": "proj-1",
                "loadbalancer_id": lb_id,
                "protocol": "TCP",
                "lb_algorithm": "ROUND_ROBIN",
                "members": [member],
                "health_monitor": None,  # SERVER name (two words)
            }
        )
        listener = _OrmObj(
            {
                "listener_id": "l-1",
                "project_id": "proj-1",
                "loadbalancer_id": lb_id,
                "protocol": "TCP",
                "protocol_port": 80,
                "default_pool": pool,
            }
        )
        lb = _OrmObj(
            {
                "loadbalancer_id": lb_id,
                "project_id": "proj-1",
                "vip": {  # SERVER shape: nested vip, NO flat vip_address
                    "ip_address": "10.0.0.56",
                    "subnet_id": "subnet-abc",
                    "port_id": "port-xyz",
                    "network_id": "net-1",
                },
                "listeners": [listener],
            }
        )
        return lb

    @staticmethod
    def _make_provider_lb(lb_id="lb-orm-1"):
        """A faithful *octavia-lib provider* LoadBalancer — the shape that
        ``octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer``
        emits from the DB-ORM object (OPTION A).

        Its ``to_dict(recurse=True, render_unsets=False)`` returns octavia-lib
        names — flat ``vip_address``, ``loadbalancer_id``, child
        ``default_pool``/``healthmonitor``, member ``address`` — so the REAL
        ``LoadBalancer.from_octavia`` validates it WITHOUT a pydantic error.
        The octavia util is NOT importable in the local venv, so failover()'s
        lazy ``db_loadbalancer_to_provider_loadbalancer`` is patched to return
        THIS object; the conversion fidelity itself is verified live on the box.
        """

        class _LibObj:
            def __init__(self, d):
                self._d = d
                for k, v in d.items():
                    setattr(self, k, v)

            def to_dict(self, recurse=True, render_unsets=False, **_):
                out = {}
                for k, v in self._d.items():
                    if isinstance(v, _LibObj):
                        out[k] = v.to_dict(recurse=recurse)
                    elif isinstance(v, list):
                        out[k] = [
                            x.to_dict(recurse=recurse)
                            if isinstance(x, _LibObj)
                            else x
                            for x in v
                        ]
                    else:
                        out[k] = v
                return out

        member = _LibObj(
            {
                "member_id": "m-1",
                "project_id": "proj-1",
                "pool_id": "p-1",
                "address": "10.0.0.46",  # LIB name
                "protocol_port": 80,
                "weight": 1,
                "admin_state_up": True,  # LIB name
            }
        )
        pool = _LibObj(
            {
                "pool_id": "p-1",
                "project_id": "proj-1",
                "loadbalancer_id": lb_id,
                "protocol": "TCP",
                "lb_algorithm": "ROUND_ROBIN",
                "members": [member],
                "healthmonitor": None,  # LIB name (one word)
            }
        )
        listener = _LibObj(
            {
                "listener_id": "l-1",
                "project_id": "proj-1",
                "loadbalancer_id": lb_id,
                "protocol": "TCP",
                "protocol_port": 80,
                "default_pool": pool,
            }
        )
        lb = _LibObj(
            {
                "loadbalancer_id": lb_id,
                "project_id": "proj-1",
                "vip_address": "10.0.0.56",  # LIB shape: flat
                "vip_subnet_id": "subnet-abc",
                "vip_port_id": "port-xyz",
                "vip_network_id": "net-1",
                "listeners": [listener],
            }
        )
        return lb

    def test_failover_converts_db_orm_loadbalancer_real_intent(self):
        """REGRESSION: failover must convert a *server DB-ORM* LoadBalancer into
        an intent WITHOUT raising pydantic ValidationError.

        OPTION A: failover delegates the server->lib rename to Octavia's
        ``db_loadbalancer_to_provider_loadbalancer`` (patched here to return a
        faithful octavia-lib provider LB, since the util is not importable in
        the local venv), then builds the intent with the REAL
        ``LoadBalancer.from_octavia`` (NO class patch) — so the lib->intent
        conversion is actually executed and proven not to raise. RED while
        failover called raw ``model_validate(lb)`` on the server object (server
        names -> Field required); GREEN once it converts to lib shape first.
        """
        strategy = self._make_strategy()
        db_lb = self._make_db_orm_lb()
        provider_lb = self._make_provider_lb()

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=provider_lb,
        ) as mock_convert, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = db_lb
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = None  # no old VM
            strategy.bootstrap = MagicMock()

            # Must NOT raise pydantic ValidationError.
            strategy.failover("lb-orm-1")

            # OPTION A: the server->lib conversion util is called with the raw
            # DB-ORM object the repository returned.
            mock_convert.assert_called_once_with(db_lb)

            # bootstrap must receive a usable intent built by the REAL
            # from_octavia, with flat vip_address threaded from the provider LB.
            strategy.bootstrap.assert_called_once()
            intent = strategy.bootstrap.call_args[0][0]
            assert str(getattr(intent, "vip_address", "")) == "10.0.0.56", (
                "intent.vip_address must come from the converted provider LB"
            )
            assert getattr(intent, "vip_port_id", None) == "port-xyz"
            assert getattr(intent, "vip_subnet_id", None) == "subnet-abc"

            # Step 3 replayed the listener with the create-path arity.
            strategy.listener_driver.create.assert_called_once_with(
                provider_lb.listeners[0], provider_lb
            )

            # Terminal ACTIVE push (no ValidationError -> success path).
            final_call = mock_pusher.push_lb_status.call_args_list[-1]
            assert "ACTIVE" in str(final_call)

    def test_failover_pushes_active_on_success(self):
        """AMPH-04/RUNTIME-10: on success failover calls push_lb_status with
        provisioning_status=ACTIVE and operating_status=ONLINE."""
        strategy = self._make_strategy()
        lb_id = "lb-failover-success"

        mock_lb = MagicMock()
        mock_lb.id = lb_id
        # OPTION A: failover converts the DB-ORM lb to a provider LB and iterates
        # provider_lb.listeners in Step 3 — give the CONVERTED object empty
        # listeners (no child replay for this status-focused test).
        mock_provider_lb = MagicMock()
        mock_provider_lb.id = lb_id
        mock_provider_lb.listeners = []
        mock_intent = MagicMock()
        mock_intent.id = lb_id

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=mock_provider_lb,
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_lb_cls.from_octavia.return_value = mock_intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = None
            # Mock bootstrap so it doesn't hit oslo.config
            strategy.bootstrap = MagicMock()

            strategy.failover(lb_id)

            # Must push ACTIVE + ONLINE on success (RUNTIME-10)
            mock_pusher.push_lb_status.assert_called()
            final_call = mock_pusher.push_lb_status.call_args_list[-1]
            assert "ACTIVE" in str(final_call)
            assert "ONLINE" in str(final_call)

    def test_failover_pushes_error_on_failure(self):
        """AMPH-04/D-15/RUNTIME-10: on bootstrap failure push_lb_status(ERROR)
        is called exactly once (from bootstrap itself — D-15), and failover
        does NOT add a second ERROR push (WR-03 fix).

        WR-03 fix: failover's step-2 bootstrap-catch no longer calls
        push_lb_status(ERROR) — bootstrap() is the sole ERROR push point.
        The mock bootstrap here simulates the real bootstrap's D-15 behaviour
        (push ERROR then raise) so the test reflects the correct architecture.
        """
        strategy = self._make_strategy()
        lb_id = "lb-failover-fail"

        mock_lb = MagicMock()
        mock_lb.id = lb_id
        mock_provider_lb = MagicMock()
        mock_provider_lb.id = lb_id
        mock_provider_lb.listeners = []
        mock_intent = MagicMock()
        mock_intent.id = lb_id

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=mock_provider_lb,
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_lb_cls.from_octavia.return_value = mock_intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = None

            # WR-03 fix: mock bootstrap simulates the real bootstrap's D-15
            # behaviour — push ERROR then raise.  failover's own catch must NOT
            # add a second ERROR push.
            from octavia_lib.common import constants as lib_consts

            def _bootstrap_raises(intent):
                mock_pusher.push_lb_status(
                    lb_id, provisioning_status=lib_consts.ERROR
                )
                raise RuntimeError("boot failed")

            strategy.bootstrap = MagicMock(side_effect=_bootstrap_raises)

            strategy.failover(lb_id)

            # Exactly one ERROR push — from bootstrap(), not from failover's catch
            # (WR-03 fix ensures failover's catch does NOT add a second push).
            error_calls = [
                c for c in mock_pusher.push_lb_status.call_args_list
                if "ERROR" in str(c)
            ]
            assert len(error_calls) == 1, (
                "Expected exactly 1 ERROR push (from bootstrap D-15), "
                f"got {len(error_calls)}. WR-03: failover must not double-push."
            )
            # bootstrap was called once and raised — no re-try
            strategy.bootstrap.assert_called_once()

    def test_failover_teardown_before_bootstrap(self):
        """Pitfall 7: teardown step in failover runs BEFORE bootstrap — old VM
        deleted before new one boots. No two VMs with same VIP via AAP simultaneously."""
        strategy = self._make_strategy()
        lb_id = "lb-failover-order"

        mock_lb = MagicMock()
        mock_lb.id = lb_id
        mock_provider_lb = MagicMock()
        mock_provider_lb.id = lb_id
        mock_provider_lb.listeners = []
        mock_intent = MagicMock()
        mock_intent.id = lb_id

        call_order = []

        def record_teardown(*args, **kwargs):
            call_order.append("teardown")

        def record_bootstrap(*args, **kwargs):
            call_order.append("bootstrap")

        strategy.teardown = MagicMock(side_effect=record_teardown)
        strategy.bootstrap = MagicMock(side_effect=record_bootstrap)

        mock_old_server = MagicMock()
        mock_old_server.id = "old-vm-id"

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=mock_provider_lb,
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ):
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_lb_cls.from_octavia.return_value = mock_intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = mock_old_server

            strategy.failover(lb_id)

        # Teardown MUST appear before bootstrap in call order (Pitfall 7)
        assert "teardown" in call_order
        assert "bootstrap" in call_order
        assert call_order.index("teardown") < call_order.index("bootstrap"), (
            f"Expected teardown before bootstrap, got order: {call_order}"
        )

        # FAILOVER (debug: failover-db-orm-field-mismatch cascade #1): the
        # Step-1 teardown MUST preserve the Octavia-owned VIP port so bootstrap
        # can retrieve + re-plug it onto the fresh VM. failover therefore calls
        # teardown(..., deallocate_vip=False). Deallocating it crashed the
        # rebuild ("Could not find VIP port") live on c5.metal.
        _, td_kwargs = strategy.teardown.call_args
        assert td_kwargs.get("deallocate_vip") is False, (
            "failover Step-1 teardown must be called with deallocate_vip=False "
            "to preserve the Octavia VIP port for the rebuilt VM; got "
            f"{td_kwargs}"
        )

    def test_failover_no_auto_trigger(self):
        """D-14: failover does NOT auto-trigger — it only runs when called explicitly.
        The method body must not schedule itself or set up timers/callbacks.
        We verify that calling failover once results in exactly the expected calls
        with no internal scheduling side-effects."""
        strategy = self._make_strategy()
        lb_id = "lb-failover-no-auto"

        mock_lb = MagicMock()
        mock_lb.id = lb_id
        mock_provider_lb = MagicMock()
        mock_provider_lb.id = lb_id
        mock_provider_lb.listeners = []
        mock_intent = MagicMock()
        mock_intent.id = lb_id

        with patch(
            "octavia.db.repositories"
        ) as mock_repo_mod, patch(
            "octavia.db.api"
        ), patch(
            "octavia.api.drivers.utils.db_loadbalancer_to_provider_loadbalancer",
            return_value=mock_provider_lb,
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
        ) as mock_lb_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_lb_cls.from_octavia.return_value = mock_intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_by_lb_id.return_value = None
            # Mock bootstrap so it doesn't hit oslo.config
            strategy.bootstrap = MagicMock()

            strategy.failover(lb_id)

            # bootstrap called exactly once (not scheduled again)
            strategy.bootstrap.assert_called_once()
            # The key assertion: push_lb_status is called exactly once for ACTIVE
            active_calls = [
                c for c in mock_pusher.push_lb_status.call_args_list
                if "ACTIVE" in str(c)
            ]
            assert len(active_calls) == 1, (
                f"Expected exactly 1 ACTIVE push from one failover call, got {active_calls}"
            )

    # ------------------------------------------------------------------
    # Bootstrap wire-in tests — Plan 04-04b (A6 / B2 fix)
    # ------------------------------------------------------------------

    def test_controller_worker_bootstrap_called_amphora(self):
        """A6/B2 fix: controller_worker.create_load_balancer builds the intent
        from the ORM lb via LoadBalancer.from_octavia(lb) and then calls
        strategy.bootstrap for amphora_style topology; intent has vip_subnet_id
        and project_id set.

        The create path uses ``from_octavia`` (NOT raw ``model_validate``) — the
        adapter flattens the ORM's nested ``vip`` and reconciles the octavia-lib
        field names. This is the SAME conversion OPTION A reuses in failover()
        (debug: failover-db-orm-field-mismatch)."""
        # _install_octavia_stub() (called at module load) provides all needed stubs.
        # Import controller_worker here after stubs are in place.
        from octavia_loxilb_driver.controller.controller_worker import (
            LoxiLBControllerWorker,
        )

        mock_lb = MagicMock()
        mock_lb.id = "lb-amp-1"
        mock_lb.vip_subnet_id = "subnet-amp"
        mock_lb.project_id = "project-amp"
        mock_lb.listeners = []
        mock_lb.pools = []

        mock_intent = MagicMock()
        mock_intent.id = "lb-amp-1"
        mock_intent.vip_subnet_id = "subnet-amp"
        mock_intent.project_id = "project-amp"

        mock_strategy = MagicMock()

        with patch(
            "octavia_loxilb_driver.controller.controller_worker.repo"
        ) as mock_repo_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.db_apis"
        ) as mock_db_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.CONF"
        ) as mock_conf, patch(
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer.from_octavia",
            return_value=mock_intent,
        ) as mock_from_octavia:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_db_mod.get_session.return_value = MagicMock()
            mock_conf.loxilb.deployment_topology = "amphora_style"
            mock_conf.loxilb.default_topology = "SINGLE"

            worker = LoxiLBControllerWorker.__new__(LoxiLBControllerWorker)
            worker._lb_repo = mock_repo_mod.LoadBalancerRepository.return_value
            worker._strategy = mock_strategy
            worker._run_with_listener = MagicMock()
            worker._lb_flows = MagicMock()
            worker._lb_flows.get_create_load_balancer_flow.return_value = MagicMock()

            worker.create_load_balancer("lb-amp-1", "subnet-amp")

            # from_octavia must be called with the ORM object (the adapter
            # flattens the nested vip + reconciles lib field names).
            mock_from_octavia.assert_called_once_with(mock_lb)

            # strategy.bootstrap must be called with intent that has the right attrs
            mock_strategy.bootstrap.assert_called_once_with(mock_intent)
            called_intent = mock_strategy.bootstrap.call_args[0][0]
            assert called_intent.vip_subnet_id == "subnet-amp"
            assert called_intent.project_id == "project-amp"

    def test_controller_worker_bootstrap_not_called_external(self):
        """A6: controller_worker.create_load_balancer does NOT call strategy.bootstrap
        when deployment_topology='external'."""
        from octavia_loxilb_driver.controller.controller_worker import (
            LoxiLBControllerWorker,
        )

        mock_lb = MagicMock()
        mock_lb.id = "lb-ext-1"
        mock_lb.listeners = []
        mock_lb.pools = []

        mock_strategy = MagicMock()

        with patch(
            "octavia_loxilb_driver.controller.controller_worker.repo"
        ) as mock_repo_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.db_apis"
        ) as mock_db_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.CONF"
        ) as mock_conf:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_db_mod.get_session.return_value = MagicMock()
            mock_conf.loxilb.deployment_topology = "external"
            mock_conf.loxilb.default_topology = "SINGLE"

            worker = LoxiLBControllerWorker.__new__(LoxiLBControllerWorker)
            worker._lb_repo = mock_repo_mod.LoadBalancerRepository.return_value
            worker._strategy = mock_strategy
            worker._run_with_listener = MagicMock()
            worker._lb_flows = MagicMock()
            worker._lb_flows.get_create_load_balancer_flow.return_value = MagicMock()

            worker.create_load_balancer("lb-ext-1", "subnet-ext")

            # strategy.bootstrap must NOT be called for external topology
            mock_strategy.bootstrap.assert_not_called()

    def test_controller_worker_bootstrap_validation_error_pushes_error(self):
        """B2 fix: when LoadBalancer.model_validate raises ValidationError,
        push_lb_status(ERROR) is called and strategy.bootstrap is NOT called."""
        from octavia_loxilb_driver.controller.controller_worker import (
            LoxiLBControllerWorker,
        )

        mock_lb = MagicMock()
        mock_lb.id = "lb-invalid-1"
        mock_lb.listeners = []
        mock_lb.pools = []

        mock_strategy = MagicMock()

        # Construct a real pydantic ValidationError
        try:
            from pydantic import BaseModel
            from pydantic import ValidationError as PydanticValidationError

            class _Tmp(BaseModel):
                x: int

            try:
                _Tmp(x="not-an-int")
            except PydanticValidationError as ve:
                validation_exc = ve
        except Exception:
            validation_exc = ValueError("fake validation error")

        with patch(
            "octavia_loxilb_driver.controller.controller_worker.repo"
        ) as mock_repo_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.db_apis"
        ) as mock_db_mod, patch(
            "octavia_loxilb_driver.controller.controller_worker.CONF"
        ) as mock_conf, patch(
            "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer.model_validate",
            side_effect=validation_exc,
        ), patch(
            "octavia_loxilb_driver.common.status_pusher.push_lb_status"
        ) as mock_push:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = mock_lb
            mock_db_mod.get_session.return_value = MagicMock()
            mock_conf.loxilb.deployment_topology = "amphora_style"
            mock_conf.loxilb.default_topology = "SINGLE"

            worker = LoxiLBControllerWorker.__new__(LoxiLBControllerWorker)
            worker._lb_repo = mock_repo_mod.LoadBalancerRepository.return_value
            worker._strategy = mock_strategy
            worker._run_with_listener = MagicMock()
            worker._lb_flows = MagicMock()
            worker._lb_flows.get_create_load_balancer_flow.return_value = MagicMock()

            # Should return cleanly (not raise)
            worker.create_load_balancer("lb-invalid-1", "subnet-x")

            # bootstrap must NOT be called
            mock_strategy.bootstrap.assert_not_called()
            # ERROR status must be pushed
            mock_push.assert_called()
            calls_str = str(mock_push.call_args_list)
            assert "ERROR" in calls_str

    # ------------------------------------------------------------------
    # Plan 09-04 — pair_bootstrap (HA-AS-02) + pair_teardown + dual-replay
    # (HA-AS-03). "Call the single-VM thing twice, parameterized by node index."
    # ------------------------------------------------------------------

    def _make_pair_strategy(self, vip_mode="l2_aap", ha_mode="bfd"):
        """Strategy wired for pair tests with ha_mode + bfd config knobs."""
        strategy = self._make_strategy(vip_mode=vip_mode)
        strategy._config.ha_mode = ha_mode
        strategy._config.bfd_interval = 100000
        strategy._config.bfd_retry = 3
        # bounded xSync gate must not hang the unit run.
        strategy._config.vm_boot_timeout = 1
        strategy._config.health_poll_interval = 1
        # keepalived knobs (only consumed when ha_mode == keepalived)
        strategy._config.auth_pass = "s3cret"
        strategy._config.preempt = False
        return strategy

    def _patch_pair_sdk(self):
        """Patch openstack_sdk_utils for pair tests: server group + two mgmt IPs.

        Returns the started mock so the test can assert on it (caller is
        responsible for cleanup via addCleanup-registered patchers)."""
        mock_sdk = patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ).start()
        self.addCleanup(patch.stopall)
        mock_sdk.get_sdk_connection.return_value = MagicMock()
        sg = MagicMock()
        sg.id = "sg-anti-aff"
        mock_sdk.create_server_group.return_value = sg
        # two distinct mgmt IPs resolved per node (peer-IP injection input).
        mock_sdk.get_loxilb_server_ip.side_effect = lambda conn, lb_id, *a, **k: (
            "10.0.0.10"
        )
        return mock_sdk

    def test_pair_bootstrap_boots_two_vms_one_group_one_vip_two_aap(self):
        """HA-AS-02: pair_bootstrap creates exactly ONE anti-affinity server
        group, boots exactly TWO VMs (both with scheduler_hints={'group': sg}),
        allocates exactly ONE shared VIP, and AAPs it on BOTH base ports."""
        strategy = self._make_pair_strategy(vip_mode="l2_aap")
        intent = self._make_intent(lb_id="lb-pair-1")
        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()
        mock_sdk = self._patch_pair_sdk()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ) as mock_compute_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ) as mock_vip_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ) as mock_plug_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.ha_config"
        ) as mock_ha, patch.object(
            strategy, "_replay_tree_onto_node"
        ), patch.object(
            strategy, "_wait_bfd_up"
        ):
            mock_lf.Flow.return_value = mock_flow
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"

            strategy.pair_bootstrap(intent, availability_zone=None)

            mock_engine.run.assert_called_once()
            # exactly ONE anti-affinity server group
            mock_sdk.create_server_group.assert_called_once()
            # exactly TWO VMs
            self.assertEqual(mock_compute_cls.call_count, 2)
            # both VMs scheduled into the same group. scheduler_hints is an
            # execute() input of LoxiLBComputeCreate, so it MUST be passed via
            # inject={...} — NOT as a top-level constructor kwarg, which taskflow's
            # Task.__init__ rejects ("got an unexpected keyword argument
            # 'scheduler_hints'") and which aborted pair_bootstrap live (2026-06-07).
            for call in mock_compute_cls.call_args_list:
                inj = call.kwargs.get("inject", {})
                self.assertEqual(inj.get("scheduler_hints"), {"group": "sg-anti-aff"})
                self.assertNotIn(
                    "scheduler_hints",
                    {k: v for k, v in call.kwargs.items() if k != "inject"},
                )
            # exactly ONE shared VIP alloc
            mock_vip_cls.assert_called_once()
            # AAP on BOTH base ports (one PlugVIPPort per node)
            self.assertEqual(mock_plug_cls.call_count, 2)

    def test_pair_bootstrap_per_node_user_data_by_index(self):
        """HA-AS-02: node 0 gets build_bfd_user_data(0, ...) and node 1 gets
        build_bfd_user_data(1, ...) — per-node cloud-init keyed by index."""
        strategy = self._make_pair_strategy(vip_mode="l2_aap", ha_mode="bfd")
        intent = self._make_intent(lb_id="lb-pair-ud")
        self._make_mock_engine()
        mock_flow = MagicMock()
        self._patch_pair_sdk()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.ha_config"
        ) as mock_ha, patch.object(
            strategy, "_replay_tree_onto_node"
        ), patch.object(
            strategy, "_wait_bfd_up"
        ):
            mock_lf.Flow.return_value = mock_flow
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"

            strategy.pair_bootstrap(intent, availability_zone=None)

            # build_bfd_user_data called for index 0 AND index 1
            idxs = sorted(
                c.args[0] if c.args else c.kwargs.get("idx")
                for c in mock_ha.build_bfd_user_data.call_args_list
            )
            self.assertEqual(idxs, [0, 1])
            # keepalived builder NOT used in bfd mode
            mock_ha.build_keepalived_user_data.assert_not_called()

    def test_pair_bootstrap_keepalived_mode_uses_keepalived_builder(self):
        """HA-AS-02/D-05: ha_mode=keepalived uses build_keepalived_user_data."""
        strategy = self._make_pair_strategy(vip_mode="l2_aap", ha_mode="keepalived")
        intent = self._make_intent(lb_id="lb-pair-ka")
        self._make_mock_engine()
        mock_flow = MagicMock()
        self._patch_pair_sdk()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.ha_config"
        ) as mock_ha, patch.object(
            strategy, "_replay_tree_onto_node"
        ), patch.object(
            strategy, "_wait_bfd_up"
        ):
            mock_lf.Flow.return_value = mock_flow
            mock_ha.build_keepalived_user_data.return_value = "#cloud-config\n"

            strategy.pair_bootstrap(intent, availability_zone=None)

            self.assertEqual(
                mock_ha.build_keepalived_user_data.call_count, 2
            )
            mock_ha.build_bfd_user_data.assert_not_called()

    def test_pair_bootstrap_single_error_push_on_failure(self):
        """HA-AS-02/D-15: a pair_bootstrap failure pushes ERROR exactly ONCE."""
        strategy = self._make_pair_strategy(vip_mode="l2_aap")
        intent = self._make_intent(lb_id="lb-pair-err")
        mock_engine = self._make_mock_engine()
        mock_engine.run.side_effect = RuntimeError("simulated pair flow failure")
        mock_flow = MagicMock()
        self._patch_pair_sdk()

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.ha_config"
        ) as mock_ha, patch(
            "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
        ) as mock_pusher, patch.object(
            strategy, "_replay_tree_onto_node"
        ), patch.object(
            strategy, "_wait_bfd_up"
        ):
            mock_lf.Flow.return_value = mock_flow
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"

            with self.assertRaises(RuntimeError):
                strategy.pair_bootstrap(intent, availability_zone=None)

            error_calls = [
                c for c in mock_pusher.push_lb_status.call_args_list
                if "ERROR" in str(c)
            ]
            self.assertEqual(len(error_calls), 1)

    def test_pair_bootstrap_bounded_xsync_gate_does_not_hang(self):
        """HA-AS-02/Pitfall2/D-02: the BFDUp xSync gate is bounded — when BFD
        never reports BFDUp it returns/continues after the bound (best-effort),
        it does NOT hang. _wait_bfd_up must degrade rather than raise."""
        strategy = self._make_pair_strategy(vip_mode="l2_aap")
        intent = self._make_intent(lb_id="lb-pair-gate")
        self._make_mock_engine()
        mock_flow = MagicMock()
        self._patch_pair_sdk()

        # A probe client whose bfd state is NEVER BFDUp.
        mock_probe = MagicMock()
        mock_probe.get.return_value = {
            "bfdAttr": [{"state": "BFDDown"}]
        }

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBHealthPoll"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.ha_config"
        ) as mock_ha, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient",
            return_value=mock_probe,
        ), patch.object(
            strategy, "_replay_tree_onto_node"
        ):
            mock_lf.Flow.return_value = mock_flow
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"

            # Must return (not hang, not raise) — bounded fallback per D-02.
            strategy.pair_bootstrap(intent, availability_zone=None)

    def test_wait_bfd_up_returns_true_when_bfdup(self):
        """The xSync gate returns True when GET /config/bfd/all reports BFDUp."""
        strategy = self._make_pair_strategy()
        strategy._config.vm_boot_timeout = 5
        mock_probe = MagicMock()
        mock_probe.get.return_value = {"bfdAttr": [{"state": "BFDUp"}]}
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient",
            return_value=mock_probe,
        ):
            result = strategy._wait_bfd_up("10.0.0.10")
        self.assertTrue(result)

    def test_replay_tree_onto_node_idempotent_both_nodes(self):
        """HA-AS-03/A6: _replay_tree_onto_node replays listener/pool/member/HM
        against a given node's mgmt IP via _vm_api_client(intent flat-id), and is
        safe to call once per node (idempotent rule key = VIP:port:proto)."""
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-replay-1")

        hm = MagicMock()
        member = MagicMock()
        member.address = "10.0.0.46"
        pool = MagicMock()
        pool.members = [member]
        pool.healthmonitor = hm
        pool.protocol = "TCP"
        listener = MagicMock()
        listener.default_pool = pool
        provider_lb = MagicMock()
        provider_lb.id = "lb-replay-1"
        provider_lb.listeners = [listener]

        with patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._vm_api_client",
            return_value=MagicMock(),
        ) as mock_vm_client, patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._hm_members",
            return_value=[member],
        ), patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._hm_service_proto",
            return_value="tcp",
        ):
            # call twice — both nodes, must not error (idempotent)
            strategy._replay_tree_onto_node(intent, provider_lb)
            strategy._replay_tree_onto_node(intent, provider_lb)

            # _vm_api_client keyed on the intent flat-id (NOT provider_lb).
            for call in mock_vm_client.call_args_list:
                self.assertIs(call.args[0], intent)

        # each create called once per node => twice total
        self.assertEqual(strategy.listener_driver.create.call_count, 2)
        self.assertEqual(strategy.pool_driver.create.call_count, 2)
        self.assertEqual(strategy.member_driver.create.call_count, 2)
        self.assertEqual(strategy.healthmonitor_driver.create.call_count, 2)

    def test_replay_tree_onto_node_restores_subdriver_api_clients(self):
        """WR-01: _replay_tree_onto_node must RESTORE each shared sub-driver's
        api_client after the per-node replay — otherwise later non-failover ops
        keep targeting the rebuilt VM instead of the cluster endpoint."""
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-replay-restore")

        # Record the pre-replay api_client of each shared sub-driver.
        before = {
            strategy.listener_driver: strategy.listener_driver.api_client,
            strategy.pool_driver: strategy.pool_driver.api_client,
            strategy.member_driver: strategy.member_driver.api_client,
            strategy.healthmonitor_driver:
                strategy.healthmonitor_driver.api_client,
        }

        vm_client = MagicMock(name="vm_client")
        provider_lb = MagicMock()
        provider_lb.id = "lb-replay-restore"
        provider_lb.listeners = []  # body is irrelevant; finally must restore

        with patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._vm_api_client",
            return_value=vm_client,
        ):
            strategy._replay_tree_onto_node(intent, provider_lb)

        for driver, original in before.items():
            self.assertIs(
                driver.api_client,
                original,
                "sub-driver api_client must be restored after replay (WR-01)",
            )
            self.assertIsNot(driver.api_client, vm_client)

    def test_replay_tree_onto_node_restores_api_clients_on_error(self):
        """WR-01: the restore happens even when a sub-driver create raises."""
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-replay-err")
        original = strategy.listener_driver.api_client

        listener = MagicMock()
        listener.default_pool = None
        provider_lb = MagicMock()
        provider_lb.id = "lb-replay-err"
        provider_lb.listeners = [listener]
        strategy.listener_driver.create.side_effect = RuntimeError("boom")

        with patch(
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks._vm_api_client",
            return_value=MagicMock(name="vm_client"),
        ), self.assertRaises(RuntimeError):
            strategy._replay_tree_onto_node(intent, provider_lb)

        self.assertIs(strategy.listener_driver.api_client, original)

    def test_pair_teardown_deletes_both_vms_vip_and_group_ordered(self):
        """HA-AS-03/Pitfall3: pair_teardown deletes BOTH VMs, deallocates the
        shared VIP ONCE, and deletes the anti-affinity server group AFTER both
        VM deletes (group cannot delete while members exist)."""
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-pt-1")
        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()

        order = []

        mock_sdk = patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ).start()
        self.addCleanup(patch.stopall)
        mock_sdk.get_sdk_connection.return_value = MagicMock()
        sg = MagicMock()
        sg.id = "sg-pt"
        mock_sdk.get_server_group_for_lb = MagicMock(return_value=sg)
        mock_sdk.delete_server_group.side_effect = lambda *a, **k: order.append(
            "delete_group"
        )

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeDelete"
        ) as mock_del_cls, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBDeallocateVIP"
        ) as mock_dealloc_cls:
            mock_lf.Flow.return_value = mock_flow
            mock_engine.run.side_effect = lambda *a, **k: order.append("flow_run")

            strategy.pair_teardown(intent, cascade=True)

            mock_engine.run.assert_called_once()
            # both VM deletes scheduled (one LoxiLBComputeDelete per node)
            self.assertEqual(mock_del_cls.call_count, 2)
            # shared VIP deallocated exactly once
            mock_dealloc_cls.assert_called_once()
            # server group deleted AFTER both VMs (flow_run before delete_group)
            self.assertIn("flow_run", order)
            self.assertIn("delete_group", order)
            self.assertLess(
                order.index("flow_run"), order.index("delete_group")
            )

    def test_pair_teardown_preserves_vip_when_deallocate_false(self):
        """HA-AS-03 (09-05 failover contract): pair_teardown(deallocate_vip=False)
        does NOT schedule LoxiLBDeallocateVIP — the shared VIP is preserved."""
        strategy = self._make_strategy()
        intent = self._make_intent(lb_id="lb-pt-2")
        mock_engine = self._make_mock_engine()
        mock_flow = MagicMock()

        mock_sdk = patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ).start()
        self.addCleanup(patch.stopall)
        mock_sdk.get_sdk_connection.return_value = MagicMock()
        mock_sdk.get_server_group_for_lb = MagicMock(return_value=None)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
        ) as mock_lf, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeDelete"
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBDeallocateVIP"
        ) as mock_dealloc_cls:
            mock_lf.Flow.return_value = mock_flow

            strategy.pair_teardown(intent, cascade=True, deallocate_vip=False)

            mock_engine.run.assert_called_once()
            mock_dealloc_cls.assert_not_called()

    # ------------------------------------------------------------------
    # Plan 09-05 — failover_pair (HA-AS-04): rebuild ONLY the dead node with
    # IDENTICAL HA identity; survivor untouched; VIP preserved; single ACTIVE
    # push. DISTINCT from the single-VM failover():473 (which would destroy the
    # survivor → full outage).
    # ------------------------------------------------------------------

    def _failover_pair_common_patches(self, strategy, provider_lb, intent):
        """Return the standard patch context-manager list for failover_pair tests.

        Patches the DB repo, the Option-A converter, the LoadBalancer schema,
        the sdk utils, the ha_config builders, the linear_flow + compute/VIP
        tasks, status_pusher, the BFDUp gate, and the dual-node replay so the
        method's control flow is exercised without touching the network.
        """
        # LoxiLBAllocateVIP is now part of the failover rebuild flow too (it
        # retrieves the preserved VIP port to feed PlugVIPPort). Patch it so the
        # real task __init__ (which touches CONF/SDK) is never constructed in the
        # unit env. Started + addCleanup'd out-of-band so the returned tuple arity
        # (and every caller's positional unpacking) stays unchanged.
        _p_vip = patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAllocateVIP"
        )
        _p_vip.start()
        self.addCleanup(_p_vip.stop)
        return (
            patch("octavia.db.repositories"),
            patch("octavia.db.api"),
            patch(
                "octavia.api.drivers.utils."
                "db_loadbalancer_to_provider_loadbalancer",
                return_value=provider_lb,
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.LoadBalancer"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.linear_flow"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeCreate"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.LoxiLBComputeDelete"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.LoxiLBPlugVIPPort"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.ha_config"
            ),
            patch(
                "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
            ),
        )

    def test_failover_pair_method_exists_and_distinct_from_failover(self):
        """HA-AS-04: failover_pair is a NEW method, separate from failover()."""
        strategy = self._make_strategy()
        assert hasattr(strategy, "failover_pair")
        assert callable(strategy.failover_pair)
        # It must NOT be the single-VM failover (which destroys the survivor).
        assert strategy.failover_pair is not strategy.failover

    def test_failover_pair_tears_down_only_dead_node_preserves_vip(self):
        """HA-AS-04: failover_pair(dead_idx=1) tears down ONLY the dead VM with
        deallocate_vip=False (shared VIP preserved) and does NOT call the
        single-VM failover() (which would destroy the survivor)."""
        strategy = self._make_strategy()
        lb_id = "lb-fp-1"

        mock_db_lb = MagicMock()
        mock_db_lb.id = lb_id
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"
        intent.vip_subnet_id = "subnet-abc"

        # Spy on the single-VM failover so we can prove it is NOT used.
        strategy.failover = MagicMock(
            side_effect=AssertionError(
                "failover_pair MUST NOT call the survivor-destroying failover()"
            )
        )
        teardown_spy = MagicMock()
        strategy._teardown_dead_node = teardown_spy

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf as mock_lf, p_cc, p_cd, p_plug, \
                p_ha as mock_ha, p_push:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=1)

            # The single-VM failover (survivor-destroying) is NEVER called.
            strategy.failover.assert_not_called()
            # ONLY the dead node is torn down (dead-node-specific delete that
            # preserves the survivor + the shared VIP).
            teardown_spy.assert_called_once()
            td_args = teardown_spy.call_args.args
            assert 1 in td_args, "dead node idx=1 must be the teardown target"

    def test_failover_pair_rebuilds_with_identical_ha_identity(self):
        """HA-AS-04/Pitfall 6: the replacement VM boots at the SAME --self=dead_idx
        with the survivor's mgmt IP as the --cluster peer (identical HA identity).
        """
        strategy = self._make_strategy()
        lb_id = "lb-fp-2"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"

        strategy._teardown_dead_node = MagicMock()

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf as mock_lf, p_cc, p_cd, p_plug, \
                p_ha as mock_ha, p_push:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            # The survivor's mgmt IP — the peer the rebuilt node must cluster to.
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.11"
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=1)

            # The rebuilt node's user_data is built for the SAME --self=dead_idx
            # (index 1) with the survivor IP as the peer.
            mock_ha.build_bfd_user_data.assert_called_once()
            ud_args = mock_ha.build_bfd_user_data.call_args
            idx = ud_args.args[0] if ud_args.args else ud_args.kwargs.get("idx")
            assert idx == 1, "rebuilt node must keep --self=dead_idx (1)"
            # The survivor mgmt IP must appear as the peer argument.
            assert "10.0.0.11" in str(ud_args), (
                "rebuilt node must use the survivor IP as the --cluster peer"
            )

    def test_failover_pair_identifies_dead_node_from_cistate_when_idx_none(self):
        """HA-AS-04/09-SPIKE: when dead_idx is None, failover_pair identifies the
        dead node from the cistate poll — the index NOT reporting a healthy
        MASTER (election is NOT index-deterministic: self=1 can be MASTER)."""
        strategy = self._make_strategy()
        lb_id = "lb-fp-3"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"

        strategy._teardown_dead_node = MagicMock()

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        # node 1 is MASTER (alive); node 0 is the dead one. failover_pair must
        # pick dead_idx=0, NOT assume self=0 is master.
        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf as mock_lf, p_cc, p_cd, p_plug, \
                p_ha as mock_ha, p_push, patch.object(
                    strategy, "_identify_dead_idx", return_value=0
                ) as mock_ident:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.11"
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=None)

            # The cistate-driven identification was consulted.
            mock_ident.assert_called_once()
            # The rebuilt node uses the identified dead index (0).
            ud_args = mock_ha.build_bfd_user_data.call_args
            idx = ud_args.args[0] if ud_args.args else ud_args.kwargs.get("idx")
            assert idx == 0

    def test_failover_pair_replays_onto_new_node_only(self):
        """HA-AS-04: DB-replay runs onto the rebuilt node ONLY (idempotent),
        via the reused _replay_tree_onto_node helper keyed on the intent."""
        strategy = self._make_strategy()
        lb_id = "lb-fp-4"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"

        strategy._teardown_dead_node = MagicMock()

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf as mock_lf, p_cc, p_cd, p_plug, \
                p_ha as mock_ha, p_push, patch.object(
                    strategy, "_replay_tree_onto_node"
                ) as mock_replay:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.11"
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)

            strategy.failover_pair(lb_id, dead_idx=1)

            # Replay onto the NEW node ONLY — exactly once (not once per node).
            mock_replay.assert_called_once_with(intent, provider_lb)

    def test_failover_pair_single_active_push_on_success(self):
        """HA-AS-04/D-15: exactly ONE ACTIVE/ONLINE status push at the end and
        the Option-A conversion (db->provider then from_octavia) is used."""
        strategy = self._make_strategy()
        lb_id = "lb-fp-5"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"

        strategy._teardown_dead_node = MagicMock()

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv as mock_conv, \
                p_lb as mock_lb_cls, p_sdk as mock_sdk, p_lf as mock_lf, \
                p_cc, p_cd, p_plug, p_ha as mock_ha, p_push as mock_push:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.11"
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=1)

            # Option-A conversion used (db->provider then from_octavia).
            mock_conv.assert_called_once_with(mock_db_lb)
            mock_lb_cls.from_octavia.assert_called_once_with(provider_lb)

            # Exactly ONE terminal ACTIVE push (single canonical push, D-15).
            active_calls = [
                c for c in mock_push.push_lb_status.call_args_list
                if "ACTIVE" in str(c)
            ]
            assert len(active_calls) == 1, (
                "failover_pair must push ACTIVE exactly once"
            )
            assert "ONLINE" in str(active_calls[0])

    # ------------------------------------------------------------------
    # WR-09 / T-09-19 — the MANUAL API-failover path (failover_pair with
    # dead_idx=None) must SKIP teardown+rebuild on an ambiguous cistate rather
    # than default to a guessed index. A guessed index could match the SURVIVOR
    # (stamped --self=that-index) and delete it -> full outage.
    # ------------------------------------------------------------------

    def _run_manual_failover_pair_ambiguous(self, lb_id, survivor_idx):
        """Drive failover_pair(dead_idx=None) with the REAL _identify_dead_idx
        and REAL _teardown_dead_node, an ambiguous cistate (no MASTER reported),
        and a lone surviving server stamped --self=survivor_idx. Returns the
        patched sdk + status_pusher mocks for assertions."""
        strategy = self._make_strategy()

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"
        intent.vip_subnet_id = "subnet-abc"

        # The single reachable node is the SURVIVOR. Use the REAL teardown +
        # identification so the guard is exercised end-to-end.
        survivor = self._server_with_idx("srv-survivor", survivor_idx)

        from octavia_loxilb_driver.common import openstack_sdk_utils as real

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf as mock_lf, p_cc, p_cd, p_plug, \
                p_ha as mock_ha, p_push as mock_push, patch(
                    "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
                ) as mock_poll, patch(
                    "octavia_loxilb_driver.strategy.amphora_style."
                    "LoxiLBAPIClient"
                ):
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [survivor]
            # AMBIGUOUS cistate: only the survivor is reachable and NO node
            # reports a healthy MASTER -> _identify_dead_idx returns None.
            mock_poll.return_value = {
                "http://10.0.0.10:11111": {
                    "0": {"instance": str(survivor_idx), "state": "BACKUP"}
                }
            }
            mock_lf.Flow.return_value = MagicMock()
            mock_ha.build_bfd_user_data.return_value = "#cloud-config\n"
            self._make_mock_engine()
            strategy._wait_bfd_up = MagicMock(return_value=True)
            # Real _rebuild_node would run a flow; spy to prove it is NOT called.
            strategy._rebuild_node = MagicMock()
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=None)

        return mock_sdk, mock_push, strategy

    def test_manual_failover_pair_ambiguous_does_not_delete_survivor_idx0(self):
        """WR-09/T-09-19: ambiguous manual failover with survivor=idx0 must NOT
        delete any VM and must NOT rebuild — it surfaces ERROR instead."""
        mock_sdk, mock_push, strategy = (
            self._run_manual_failover_pair_ambiguous("lb-wr09-0", survivor_idx=0)
        )
        mock_sdk.delete_vm.assert_not_called()
        strategy._rebuild_node.assert_not_called()
        strategy._replay_tree_onto_node.assert_not_called()
        # No ACTIVE push; a clear ERROR is surfaced.
        active_calls = [
            c for c in mock_push.push_lb_status.call_args_list
            if "ACTIVE" in str(c)
        ]
        assert not active_calls, "must NOT report ACTIVE on an ambiguous skip"
        error_calls = [
            c for c in mock_push.push_lb_status.call_args_list
            if "ERROR" in str(c)
        ]
        assert error_calls, "ambiguous manual failover must surface ERROR"

    def test_manual_failover_pair_ambiguous_does_not_delete_survivor_idx1(self):
        """WR-09/T-09-19: the dangerous case — survivor stamped --self=1. The
        OLD best-effort default of dead_idx=1 would positively match and DELETE
        THE SURVIVOR. The guard must SKIP teardown+rebuild instead."""
        mock_sdk, mock_push, strategy = (
            self._run_manual_failover_pair_ambiguous("lb-wr09-1", survivor_idx=1)
        )
        # The crux: the survivor (idx 1) must NOT be deleted.
        mock_sdk.delete_vm.assert_not_called()
        strategy._rebuild_node.assert_not_called()
        strategy._replay_tree_onto_node.assert_not_called()
        error_calls = [
            c for c in mock_push.push_lb_status.call_args_list
            if "ERROR" in str(c)
        ]
        assert error_calls, "ambiguous manual failover must surface ERROR"

    # ------------------------------------------------------------------
    # DEF-12-01 — a user-triggered loadbalancer_failover of a HEALTHY A/S pair
    # (no dead node; native-BFD cistate index-blind) must be a no-op SUCCESS
    # (push ACTIVE), NOT ERROR. Distinct from the genuinely-degraded ambiguous
    # case above (no MASTER reachable -> ERROR). Live c5.metal 2026-06-16:
    # test_load_balancer_failover wedged every A/S LB in ERROR before this fix.
    # ------------------------------------------------------------------

    def test_manual_failover_pair_healthy_index_blind_pushes_active(self):
        """DEF-12-01: a MASTER IS serving but the cistate ``instance`` is
        index-blind (``llb-inst0``) so no dead index can be named. The LB is
        fully redundant -> manual failover is a no-op SUCCESS: push ACTIVE,
        delete/rebuild NOTHING (T-09-19 survivor protection still holds)."""
        strategy = self._make_strategy()
        lb_id = "lb-def1201"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"
        intent.vip_subnet_id = "subnet-abc"

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf, p_cc, p_cd, p_plug, \
                p_ha, p_push as mock_push, patch(
                    "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
                ) as mock_poll, patch(
                    "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
                ):
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"
            # HEALTHY but index-blind: a MASTER is serving, but ``instance`` is
            # the non-numeric native-BFD id -> _identify_dead_idx returns None
            # while _pair_cluster_healthy sees the MASTER and returns True.
            mock_poll.return_value = {
                "http://10.0.0.10:11111": {
                    "0": {"instance": "llb-inst0", "state": "MASTER"}
                }
            }
            strategy._rebuild_node = MagicMock()
            strategy._teardown_dead_node = MagicMock()
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=None)

            # No node touched (T-09-19 preserved).
            strategy._teardown_dead_node.assert_not_called()
            strategy._rebuild_node.assert_not_called()
            # The crux of DEF-12-01: a healthy manual failover reports ACTIVE,
            # NOT ERROR.
            error_calls = [
                c for c in mock_push.push_lb_status.call_args_list
                if "ERROR" in str(c)
            ]
            assert not error_calls, (
                "healthy A/S manual failover must NOT surface ERROR (DEF-12-01)"
            )
            active_calls = [
                c for c in mock_push.push_lb_status.call_args_list
                if "ACTIVE" in str(c)
            ]
            assert active_calls, (
                "healthy A/S manual failover must report ACTIVE (no-op success)"
            )

    def test_pair_cluster_healthy_true_when_master_reachable(self):
        """_pair_cluster_healthy: a reachable node reporting MASTER -> True
        (index-independent — works even when ``instance`` is index-blind)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-pch-1"
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ):
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"
            mock_poll.return_value = {
                "http://10.0.0.10:11111": {
                    "0": {"instance": "llb-inst0", "state": "MASTER"}
                }
            }
            assert strategy._pair_cluster_healthy(intent) is True

    def test_pair_cluster_healthy_false_when_no_master(self):
        """_pair_cluster_healthy: reachable but only BACKUP reported (no serving
        MASTER) -> False (genuinely degraded -> failover_pair surfaces ERROR)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-pch-2"
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ):
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.10"
            mock_poll.return_value = {
                "http://10.0.0.10:11111": {
                    "0": {"instance": "0", "state": "BACKUP"}
                }
            }
            assert strategy._pair_cluster_healthy(intent) is False

    def test_pair_cluster_healthy_false_when_unreachable(self):
        """_pair_cluster_healthy: no reachable mgmt IP -> False (never raises)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-pch-3"
        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = None
            assert strategy._pair_cluster_healthy(intent) is False

    # ------------------------------------------------------------------
    # DEF-12-01 (round 2) — the master/health probe is ORDER-INDEPENDENT.
    # The live RED: get_loxilb_server_ip returned server[0]=.151 (BACKUP), the
    # real MASTER .236 was never queried, both probes said "no MASTER" and a
    # HEALTHY manual A/S failover wedged in ERROR. These tests pin the fix:
    # ALL pair nodes are polled, so the MASTER is found even when it is the
    # SECOND-returned node. All-unreachable still -> safe (False -> ERROR).
    # ------------------------------------------------------------------

    # cistate the LIVE pair reported: .151 (the server[0] BACKUP) vs the real
    # MASTER on .236. Keyed per-endpoint so the poll mock can return ONLY the
    # nodes the probe client was actually built to query — faithfully modeling
    # cistate_poller.poll_cluster_roles, which probes each client.endpoint
    # independently. This is what makes the regression DISCRIMINATE: the pre-fix
    # single-IP (.151=BACKUP) client sees no MASTER, the fixed all-node client
    # does.
    _R2_CISTATE = {
        "http://10.0.0.151:11111": {"0": {"instance": "0", "state": "BACKUP"}},
        "http://10.0.0.236:11111": {"0": {"instance": "1", "state": "MASTER"}},
    }

    def _poll_only_probed_endpoints(self, mock_client_cls):
        """Build a poll_cluster_roles side_effect that returns _R2_CISTATE
        entries ONLY for the endpoints the probe LoxiLBAPIClient was constructed
        with (via endpoints_override). Mirrors the real poller (per-endpoint
        probe) so a single-node probe genuinely misses a MASTER on another node.
        """
        def _side_effect(client):
            eps = []
            for call in mock_client_cls.call_args_list:
                override = call.kwargs.get("endpoints_override")
                if override:
                    eps = override
            return {
                ep: self._R2_CISTATE[ep]
                for ep in eps
                if ep in self._R2_CISTATE
            }

        return _side_effect

    def test_pair_cluster_healthy_true_when_master_is_second_node(self):
        """DEF-12-01 r2 regression: the BACKUP sorts FIRST, the MASTER is the
        SECOND pair node. The old single-node (server[0]=BACKUP) probe returned
        False; the order-independent multi-node probe must return True. The poll
        mock returns ONLY the probed endpoints, so this FAILS against pre-fix
        code (which builds a .151-only client)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-r2-2nd"
        with patch.object(
            strategy,
            "_resolve_pair_node_ips",
            return_value=[
                {"server": MagicMock(), "api_ip": "10.0.0.151",
                 "peer_ip": "10.0.0.151"},
                {"server": MagicMock(), "api_ip": "10.0.0.236",
                 "peer_ip": "10.0.0.236"},
            ],
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ) as mock_client_cls:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            # Pre-fix fallback would resolve only server[0]=.151 (BACKUP).
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.151"
            mock_poll.side_effect = self._poll_only_probed_endpoints(
                mock_client_cls
            )
            assert strategy._pair_cluster_healthy(intent) is True

    def test_pair_cluster_healthy_false_when_all_nodes_unreachable(self):
        """DEF-12-01 r2: both pair node IPs resolve but BOTH degrade to {} in
        poll_cluster_roles (unreachable). No MASTER anywhere -> False (T-09-19
        survivor protection: failover_pair surfaces ERROR, touches no node)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-r2-unreach"
        with patch.object(
            strategy,
            "_resolve_pair_node_ips",
            return_value=[
                {"server": MagicMock(), "api_ip": "10.0.0.151",
                 "peer_ip": "10.0.0.151"},
                {"server": MagicMock(), "api_ip": "10.0.0.236",
                 "peer_ip": "10.0.0.236"},
            ],
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ):
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_poll.return_value = {
                "http://10.0.0.151:11111": {},
                "http://10.0.0.236:11111": {},
            }
            assert strategy._pair_cluster_healthy(intent) is False

    def test_identify_dead_idx_finds_master_on_second_node(self):
        """DEF-12-01 r2: the MASTER (numeric instance "1") is the SECOND-returned
        node. _identify_dead_idx must scan ALL nodes and return 1 - master_idx
        == 0, regardless of pair-node order. The per-endpoint poll mock makes
        this FAIL against the pre-fix .151-only probe (no MASTER -> None)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-r2-idx"
        with patch.object(
            strategy,
            "_resolve_pair_node_ips",
            return_value=[
                {"server": MagicMock(), "api_ip": "10.0.0.151",
                 "peer_ip": "10.0.0.151"},
                {"server": MagicMock(), "api_ip": "10.0.0.236",
                 "peer_ip": "10.0.0.236"},
            ],
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ) as mock_client_cls:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.151"
            mock_poll.side_effect = self._poll_only_probed_endpoints(
                mock_client_cls
            )
            assert strategy._identify_dead_idx(intent) == 0

    def test_identify_dead_idx_none_when_no_node_reports_parseable_master(self):
        """WR-09 preserved under the multi-node probe: when NO node reports a
        single parseable numeric MASTER (here both index-blind ``llb-inst0``
        MASTER ids), _identify_dead_idx returns None — failover_pair then SKIPS
        teardown rather than guessing an index (survivor protection)."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-r2-blind"
        with patch.object(
            strategy,
            "_resolve_pair_node_ips",
            return_value=[
                {"server": MagicMock(), "api_ip": "10.0.0.151",
                 "peer_ip": "10.0.0.151"},
                {"server": MagicMock(), "api_ip": "10.0.0.236",
                 "peer_ip": "10.0.0.236"},
            ],
        ), patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
        ) as mock_poll, patch(
            "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
        ):
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_poll.return_value = {
                "http://10.0.0.151:11111": {
                    "0": {"instance": "llb-inst0", "state": "MASTER"}
                },
                "http://10.0.0.236:11111": {
                    "0": {"instance": "llb-inst0", "state": "MASTER"}
                },
            }
            assert strategy._identify_dead_idx(intent) is None

    def test_manual_failover_pair_master_is_second_node_pushes_active(self):
        """DEF-12-01 r2 end-to-end: the live RED reproduced. A user-triggered
        failover_pair(dead_idx=None) on a HEALTHY pair whose MASTER is the
        SECOND-returned node drives the REAL _identify_dead_idx /
        _pair_cluster_healthy. Must push ACTIVE (no-op success), NEVER ERROR,
        and touch NO node (T-09-19)."""
        strategy = self._make_strategy()
        lb_id = "lb-r2-e2e"

        mock_db_lb = MagicMock()
        provider_lb = MagicMock()
        provider_lb.id = lb_id
        provider_lb.listeners = []
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_port_id = "port-shared"
        intent.vip_subnet_id = "subnet-abc"

        (
            p_repo, p_api, p_conv, p_lb, p_sdk, p_lf, p_cc, p_cd, p_plug,
            p_ha, p_push,
        ) = self._failover_pair_common_patches(strategy, provider_lb, intent)

        # The order-independent probe enumerates ALL pair nodes; the BACKUP
        # sorts first, the MASTER is the SECOND-returned node.
        strategy._resolve_pair_node_ips = MagicMock(
            return_value=[
                {"server": MagicMock(), "api_ip": "10.0.0.151",
                 "peer_ip": "10.0.0.151"},
                {"server": MagicMock(), "api_ip": "10.0.0.236",
                 "peer_ip": "10.0.0.236"},
            ]
        )

        with p_repo as mock_repo_mod, p_api, p_conv, p_lb as mock_lb_cls, \
                p_sdk as mock_sdk, p_lf, p_cc, p_cd, p_plug, \
                p_ha, p_push as mock_push, patch(
                    "octavia_loxilb_driver.ha.cistate_poller.poll_cluster_roles"
                ) as mock_poll, patch(
                    "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
                ) as mock_client_cls:
            mock_repo_mod.LoadBalancerRepository.return_value.get.return_value = (
                mock_db_lb
            )
            mock_lb_cls.from_octavia.return_value = intent
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            # Pre-fix fallback would resolve only server[0]=.151 (BACKUP).
            mock_sdk.get_loxilb_server_ip.return_value = "10.0.0.151"
            # FIRST node = BACKUP (.151), SECOND node = the serving MASTER
            # (.236, index-blind ``llb-inst0`` so _identify_dead_idx stays None
            # while _pair_cluster_healthy sees the MASTER) — the exact live
            # topology. The per-endpoint poll mock returns ONLY the probed
            # endpoints, so against the pre-fix .151-only probe this wedges in
            # ERROR (the live RED); the fix probes both and pushes ACTIVE.
            cistate = {
                "http://10.0.0.151:11111": {
                    "0": {"instance": "0", "state": "BACKUP"}
                },
                "http://10.0.0.236:11111": {
                    "0": {"instance": "llb-inst0", "state": "MASTER"}
                },
            }

            def _poll_probed(client):
                eps = []
                for call in mock_client_cls.call_args_list:
                    override = call.kwargs.get("endpoints_override")
                    if override:
                        eps = override
                return {ep: cistate[ep] for ep in eps if ep in cistate}

            mock_poll.side_effect = _poll_probed
            strategy._rebuild_node = MagicMock()
            strategy._teardown_dead_node = MagicMock()
            strategy._replay_tree_onto_node = MagicMock()

            strategy.failover_pair(lb_id, dead_idx=None)

            # No node touched (T-09-19 preserved).
            strategy._teardown_dead_node.assert_not_called()
            strategy._rebuild_node.assert_not_called()
            error_calls = [
                c for c in mock_push.push_lb_status.call_args_list
                if "ERROR" in str(c)
            ]
            assert not error_calls, (
                "master-is-second-node manual failover must NOT surface ERROR "
                "(DEF-12-01 r2)"
            )
            active_calls = [
                c for c in mock_push.push_lb_status.call_args_list
                if "ACTIVE" in str(c)
            ]
            assert active_calls, (
                "healthy A/S manual failover must report ACTIVE (no-op success)"
            )

    # ------------------------------------------------------------------
    # CR-03 / T-09-18 — _teardown_dead_node must delete the DEAD node by its
    # --self metadata identity, NEVER the surviving MASTER by list position.
    # ------------------------------------------------------------------

    def _server_with_idx(self, server_id, self_idx):
        """Build a mock Nova server stamped with a --self metadata index."""
        from octavia_loxilb_driver.common import openstack_sdk_utils

        srv = MagicMock()
        srv.id = server_id
        if self_idx is None:
            srv.metadata = {}
        else:
            srv.metadata = {
                openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: str(self_idx)
            }
        return srv

    def test_teardown_dead_node_deletes_by_self_idx_metadata(self):
        """CR-03: the dead node is matched by its --self metadata, not position."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-td-1"
        # Nova returns the SURVIVOR (idx 0) FIRST, dead (idx 1) second.
        survivor = self._server_with_idx("srv-survivor", 0)
        dead = self._server_with_idx("srv-dead", 1)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [survivor, dead]

            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_called_once()
            deleted_id = mock_sdk.delete_vm.call_args.args[1]
            self.assertEqual(deleted_id, "srv-dead")

    def test_teardown_dead_node_never_deletes_survivor_on_reversed_order(self):
        """CR-03/T-09-18: even when Nova lists the dead node at position 0 (so a
        positional servers[dead_idx] pick would hit the SURVIVOR), the survivor
        is never deleted — match is by --self metadata."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-td-2"
        # dead_idx=0, but Nova lists dead (idx 0) FIRST and survivor (idx 1)
        # second. A positional servers[0] pick would still be the dead one here;
        # to model the dangerous case use dead_idx=1 with dead listed first.
        dead = self._server_with_idx("srv-dead", 1)       # position 0
        survivor = self._server_with_idx("srv-survivor", 0)  # position 1

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [dead, survivor]

            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_called_once()
            deleted_id = mock_sdk.delete_vm.call_args.args[1]
            self.assertEqual(deleted_id, "srv-dead")
            self.assertNotEqual(deleted_id, "srv-survivor")

    def test_teardown_dead_node_elimination_when_dead_untagged(self):
        """CR-03: a legacy/untagged dead VM is identified by ELIMINATION — the
        survivor is positively tagged, so the other (untagged) one is the dead."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-td-3"
        survivor = self._server_with_idx("srv-survivor", 0)  # tagged survivor
        dead = self._server_with_idx("srv-dead-legacy", None)  # untagged

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [survivor, dead]

            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_called_once()
            self.assertEqual(
                mock_sdk.delete_vm.call_args.args[1], "srv-dead-legacy"
            )

    def test_teardown_dead_node_skips_when_cannot_identify(self):
        """CR-03/T-09-18: when neither node can be positively identified, SKIP
        the delete entirely rather than risk deleting the survivor."""
        strategy = self._make_strategy()
        intent = MagicMock()
        intent.id = "lb-td-4"
        # Both untagged (legacy pair) — ambiguous, cannot tell which is alive.
        a = self._server_with_idx("srv-a", None)
        b = self._server_with_idx("srv-b", None)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            from octavia_loxilb_driver.common import openstack_sdk_utils as real
            mock_sdk.LOXILB_SELF_IDX_META_KEY = real.LOXILB_SELF_IDX_META_KEY
            mock_sdk.get_server_self_idx.side_effect = real.get_server_self_idx
            mock_sdk.list_loxilb_servers_for_lb.return_value = [a, b]

            strategy._teardown_dead_node(intent, dead_idx=1, conn=MagicMock())

            mock_sdk.delete_vm.assert_not_called()


class TestAmphoraStyleBFDPeering(unittest.TestCase):
    """U1 / HA-AS-02 post-boot BFD peering (_establish/_teardown_bfd_peering).

    Both A/S nodes boot --self-only (peer IP unknowable pre-boot). Once both
    VMs are up, the worker POSTs a peer BFD session to EACH node so the in-guest
    cluster module starts BFD, elects a MASTER, and drives VIP failover.
    """

    def _make_strategy(self, bfd_peer_network="mgmt"):
        sub_driver_patches = [
            patch("octavia_loxilb_driver.strategy.amphora_style.loadbalancer_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.listener_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.pool_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.member_driver"),
            patch("octavia_loxilb_driver.strategy.amphora_style.healthmonitor_driver"),
        ]
        for p in sub_driver_patches:
            p.start()
            self.addCleanup(p.stop)

        from octavia_loxilb_driver.strategy.amphora_style import AmphoraStyleStrategy

        config = MagicMock()
        config.bfd_peer_network = bfd_peer_network
        config.mgmt_network_id = "lb-mgmt-net"
        config.bfd_interval = 100000
        config.bfd_retry = 3
        config.api_use_ssl = False
        config.api_port = 11111
        config.vm_boot_timeout = 3
        config.health_poll_interval = 1
        return AmphoraStyleStrategy(
            api_client=MagicMock(),
            resource_mapper=MagicMock(),
            config=config,
        )

    def _intent(self, lb_id="lb-bfd", vip_subnet="subnet-vip"):
        intent = MagicMock()
        intent.id = lb_id
        intent.vip_subnet_id = vip_subnet
        return intent

    def _patch_single_target_clients(self, strategy):
        """Patch _single_target_client to hand out a distinct mock per api_ip.

        Returns the {api_ip: mock_client} registry so tests can assert the
        per-node post/delete calls.
        """
        clients = {}

        def _factory(api_ip):
            clients.setdefault(api_ip, MagicMock())
            return clients[api_ip]

        p = patch.object(
            strategy, "_single_target_client", side_effect=_factory
        )
        p.start()
        self.addCleanup(p.stop)
        return clients

    def test_establish_posts_to_both_nodes_mgmt(self):
        """mgmt mode: POST a peer session to BOTH nodes, remote/source swapped."""
        strategy = self._make_strategy(bfd_peer_network="mgmt")
        intent = self._intent()
        s0, s1 = MagicMock(name="s0"), MagicMock(name="s1")
        mgmt = {s0: "10.10.0.5", s1: "10.10.0.6"}
        clients = self._patch_single_target_clients(strategy)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.list_loxilb_servers_for_lb.return_value = [s0, s1]
            mock_sdk.get_server_fixed_ip_on_network.side_effect = (
                lambda conn, srv, ref: mgmt[srv]
            )

            peered = strategy._establish_bfd_peering(
                MagicMock(), intent.id, intent
            )

        self.assertEqual(peered, 2)
        clients["10.10.0.5"].post_bfd_session.assert_called_once_with(
            remote_ip="10.10.0.6", source_ip="10.10.0.5",
            interval=100000, retry_count=3,
        )
        clients["10.10.0.6"].post_bfd_session.assert_called_once_with(
            remote_ip="10.10.0.5", source_ip="10.10.0.6",
            interval=100000, retry_count=3,
        )

    def test_establish_vip_mode_peers_over_vip_ip_but_targets_mgmt_api(self):
        """vip mode: BFD source/remote are the VIP-net IPs; the API POST still
        targets each node's mgmt IP."""
        strategy = self._make_strategy(bfd_peer_network="vip")
        intent = self._intent()
        s0, s1 = MagicMock(name="s0"), MagicMock(name="s1")
        mgmt = {s0: "10.10.0.5", s1: "10.10.0.6"}
        vip = {s0: "10.0.0.21", s1: "10.0.0.22"}
        clients = self._patch_single_target_clients(strategy)

        def _fixed_ip(conn, srv, ref):
            return mgmt[srv] if ref == "lb-mgmt-net" else vip[srv]

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.list_loxilb_servers_for_lb.return_value = [s0, s1]
            mock_sdk.get_network_name_for_subnet.return_value = "tenant-net"
            mock_sdk.get_server_fixed_ip_on_network.side_effect = _fixed_ip

            peered = strategy._establish_bfd_peering(
                MagicMock(), intent.id, intent
            )

        self.assertEqual(peered, 2)
        # Node s0: reachable on its mgmt IP, peers VIP->VIP.
        clients["10.10.0.5"].post_bfd_session.assert_called_once_with(
            remote_ip="10.0.0.22", source_ip="10.0.0.21",
            interval=100000, retry_count=3,
        )
        clients["10.10.0.6"].post_bfd_session.assert_called_once_with(
            remote_ip="10.0.0.21", source_ip="10.0.0.22",
            interval=100000, retry_count=3,
        )

    def test_establish_degrades_when_fewer_than_two_nodes(self):
        """Only one node resolvable -> skip peering, return 0, no POST."""
        strategy = self._make_strategy()
        intent = self._intent()
        s0 = MagicMock(name="s0")
        clients = self._patch_single_target_clients(strategy)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.list_loxilb_servers_for_lb.return_value = [s0]
            mock_sdk.get_server_fixed_ip_on_network.side_effect = (
                lambda conn, srv, ref: "10.10.0.5"
            )

            peered = strategy._establish_bfd_peering(
                MagicMock(), intent.id, intent
            )

        self.assertEqual(peered, 0)
        self.assertEqual(clients, {})

    def test_establish_best_effort_on_post_failure(self):
        """A per-node POST failure is logged, not raised; the other still peers."""
        strategy = self._make_strategy()
        intent = self._intent()
        s0, s1 = MagicMock(name="s0"), MagicMock(name="s1")
        mgmt = {s0: "10.10.0.5", s1: "10.10.0.6"}
        clients = self._patch_single_target_clients(strategy)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.list_loxilb_servers_for_lb.return_value = [s0, s1]
            mock_sdk.get_server_fixed_ip_on_network.side_effect = (
                lambda conn, srv, ref: mgmt[srv]
            )
            # Force the first node's POST to fail.
            clients_will = self._client_for("10.10.0.5", clients)
            clients_will.post_bfd_session.side_effect = RuntimeError("boom")

            peered = strategy._establish_bfd_peering(
                MagicMock(), intent.id, intent
            )

        # One node failed, the other succeeded — best-effort, no raise.
        self.assertEqual(peered, 1)

    def _client_for(self, api_ip, registry):
        registry.setdefault(api_ip, MagicMock())
        return registry[api_ip]

    def test_wait_bfd_up_parses_Attr_envelope(self):
        """_wait_bfd_up detects BFDUp from the live {"Attr":[...]} envelope.

        Regression: the poll parsed bfdAttr/attr (NEVER present on real loxilb,
        which wraps the list under "Attr"), so it spun the full vm_boot_timeout
        even with BFD up — stalling pair_bootstrap and the LB in PENDING_CREATE.
        """
        strategy = self._make_strategy()
        client = MagicMock()
        client.get.return_value = {
            "Attr": [{"state": "BFDUp", "remoteIp": "192.168.0.74"}]
        }
        with patch.object(
            strategy, "_single_target_client", return_value=client
        ):
            self.assertTrue(strategy._wait_bfd_up("192.168.0.176", "lb-bfd"))
        client.get.assert_called()

    def test_teardown_deletes_each_node_session(self):
        """_teardown_bfd_peering DELETEs each node's peer session best-effort."""
        strategy = self._make_strategy()
        intent = self._intent()
        s0, s1 = MagicMock(name="s0"), MagicMock(name="s1")
        mgmt = {s0: "10.10.0.5", s1: "10.10.0.6"}
        clients = self._patch_single_target_clients(strategy)

        with patch(
            "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
        ) as mock_sdk:
            mock_sdk.list_loxilb_servers_for_lb.return_value = [s0, s1]
            mock_sdk.get_server_fixed_ip_on_network.side_effect = (
                lambda conn, srv, ref: mgmt[srv]
            )

            strategy._teardown_bfd_peering(MagicMock(), intent.id, intent)

        clients["10.10.0.5"].delete_bfd_session.assert_called_once_with(
            remote_ip="10.10.0.6"
        )
        clients["10.10.0.6"].delete_bfd_session.assert_called_once_with(
            remote_ip="10.10.0.5"
        )


if __name__ == "__main__":
    unittest.main()
