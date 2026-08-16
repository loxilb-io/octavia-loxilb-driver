# Copyright 2025 LoxiLB
# Licensed under the Apache License, Version 2.0

import ipaddress

import tenacity
from octavia.common import base_taskflow, constants
from octavia.db import api as db_apis
from octavia.db import repositories as repo
from oslo_config import cfg
from oslo_log import log as logging
from sqlalchemy.orm import exc as db_exceptions

from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.common import (
    exceptions,
    loxilb_network_config,
    network_utils,
    openstack_sdk_utils,
)
from octavia_loxilb_driver.controller.worker.flows import (
    healthmonitor_flows,
    l7policy_flows,
    l7rule_flows,
    listener_flows,
    loadbalancer_flows,
    member_flows,
    pool_flows,
)
from octavia_loxilb_driver.controller.worker.tasks.loxilb_status_listener import (
    LoxiLBStatusListener,
)

CONF = cfg.CONF
LOG = logging.getLogger(__name__)

# Retry configuration
RETRY_ATTEMPTS = 3
RETRY_INITIAL_DELAY = 1
RETRY_BACKOFF = 2
RETRY_MAX = 30


def _operating_status_on_success(resource_type, obj, updates=None, pool=None):
    """operating_status to push for a resource on create/update flow SUCCESS.

    Bug #29/#31: the status listener used to push a blanket ONLINE, but the
    Octavia API (exercised by octavia-tempest-plugin) expects:

      * ``OFFLINE``     — when the resource has ``admin_state_up`` false;
      * ``NO_MONITOR``  — for a member whose pool has no health monitor;
      * ``ONLINE``      — otherwise (the healthy default).

    Bug #43 (pool-standalone-status): a POOL's operating_status is keyed on
    listener binding, NOT on members. octavia-tempest-plugin test_pool.py
    (L450-474) asserts:

      * ``ONLINE``  — iff the pool is attached to a listener (live test), and
      * ``OFFLINE`` — if the pool sits directly on the LB (standalone),
        regardless of whether it has members.

    A standalone (listener-less) pool was over-reported ONLINE, failing the
    PoolAPITest ``*_pool_standalone_create`` assertions. Octavia's own data
    model exposes the binding as ``pool.listeners`` (empty list for a standalone
    pool); an admin-down pool stays OFFLINE irrespective of the binding.

    Health-derived ONLINE/ERROR transitions for monitored resources are owned
    by the HeartbeatService, not this synchronous push. Octavia's DB data
    models expose ``admin_state_up`` as ``.enabled``; provider update dicts use
    the API name ``admin_state_up``.
    """
    enabled = getattr(obj, "enabled", True)
    if updates:
        enabled = updates.get("admin_state_up", updates.get("enabled", enabled))
    if enabled is False:
        return constants.OFFLINE
    if resource_type == "member" and not getattr(pool, "health_monitor", None):
        return constants.NO_MONITOR
    if resource_type == "pool":
        # #43: ONLINE only when bound to a listener; a standalone pool that
        # sits directly on the LB is OFFLINE (Octavia API semantics).
        return constants.ONLINE if getattr(obj, "listeners", None) \
            else constants.OFFLINE
    return constants.ONLINE


class LoxiLBControllerWorker(base_taskflow.BaseTaskFlowEngine):
    """Enhanced LoxiLB Controller Worker."""

    def __init__(self, strategy=None):
        """Initialize the controller worker.

        :param strategy: BackendStrategy instance threaded from ConsumerService
            via cmd/loxilb_controller_worker.py:main() (D-55). When present,
            sub-drivers are sourced from strategy.get_sub_drivers() so the
            worker operates against the strategy's sub-driver tuple.
            For ExternalClusterStrategy this is behaviourally identical to the
            pre-Phase-3 path; for AmphoraStyleStrategy Phase 4 will inject
            wrapped sub-drivers.
        """
        # Store the strategy for future use by sub-driver dispatch.
        self._strategy = strategy

        # Initialize repositories
        self._lb_repo = repo.LoadBalancerRepository()
        self._listener_repo = repo.ListenerRepository()
        self._pool_repo = repo.PoolRepository()
        self._member_repo = repo.MemberRepository()
        self._health_mon_repo = repo.HealthMonitorRepository()
        self._l7policy_repo = repo.L7PolicyRepository()
        self._l7rule_repo = repo.L7RuleRepository()

        # Initialize flows
        self._lb_flows = loadbalancer_flows.LoadBalancerFlows()
        self._listener_flows = listener_flows.ListenerFlows()
        self._pool_flows = pool_flows.PoolFlows()
        self._member_flows = member_flows.MemberFlows()
        self._health_monitor_flows = healthmonitor_flows.HealthMonitorFlows()
        self._l7policy_flows = l7policy_flows.L7PolicyFlows()
        self._l7rule_flows = l7rule_flows.L7RuleFlows()

        # If a strategy is provided, obtain the canonical sub-driver set from
        # it. This allows Phase 4 AmphoraStyleStrategy to inject wrapped
        # sub-drivers without changing the worker's call sites.
        if strategy is not None:
            try:
                self._sub_drivers = strategy.get_sub_drivers()
                LOG.info(
                    "loxilb: controller worker initialised with strategy=%s",
                    type(strategy).__name__,
                )
            except NotImplementedError:
                # AmphoraStyleStrategy raises NotImplementedError in Phase 3.
                # Log a warning and continue — Phase 4 will fill this in.
                LOG.warning(
                    "loxilb: strategy.get_sub_drivers() raised NotImplementedError "
                    "(expected for AmphoraStyleStrategy in Phase 3). "
                    "Using direct flow-based sub-drivers.",
                )
                self._sub_drivers = None
        else:
            self._sub_drivers = None

        super().__init__()

    def _repo_get(self, repo, obj_id, **filters):
        """Run ``repo.get`` with a context-managed DB session (#40 pool leak).

        Every DB session acquired via ``db_apis.get_session()`` MUST be
        deterministically returned to the QueuePool. Octavia's
        ``BaseRepository.get`` returns a detached ``to_data_model()`` POPO (not
        a live ORM object), so the session can be closed immediately after the
        call without risking DetachedInstanceError on the returned graph. The
        ``with`` block guarantees the connection is released on every path,
        including when ``repo.get`` raises.
        """
        with db_apis.get_session() as session:
            return repo.get(session, id=obj_id, **filters)

    def _repo_update(self, repo, obj_id, **updates):
        """Run ``repo.update`` with a context-managed DB session (#40 pool leak).

        Mirrors :meth:`_repo_get`: wraps the session in a ``with`` block so the
        connection is always returned to the pool, including on the error path.
        """
        with db_apis.get_session() as session:
            return repo.update(session, obj_id, **updates)

    def _build_lb_intent_or_error(self, lb, load_balancer_id):
        """Build the LoadBalancer intent from the ORM object, or push ERROR.

        Shared by the amphora_style and external create-dispatch branches. The
        ORM LoadBalancer has NO flat vip_address — the VIP is a nested ``vip``
        relationship; the ``from_octavia`` adapter flattens it into the intent's
        vip_* fields and tolerates the ORM's superset of attrs (extra='ignore').
        ``model_validate(lb)`` alone raised "vip_address Field required" (live
        c5.metal 2026-06-01).

        On build failure this logs, pushes ``provisioning_status=ERROR`` via the
        status pusher (so Octavia finalises the row rather than wedging it in
        PENDING_CREATE), and returns ``None`` — the caller MUST return without
        running the CRUD flow (no half-created LB, T-11-07).

        :returns: the built ``LoadBalancer`` intent, or ``None`` on failure.
        """
        from octavia_loxilb_driver.schema.octavia_intent.load_balancer import (
            LoadBalancer,
        )

        try:
            return LoadBalancer.from_octavia(lb)
        except Exception as exc:
            LOG.error(
                "loxilb: intent build failed for lb=%s, cannot bootstrap: %s",
                load_balancer_id,
                exc,
            )
            from octavia_lib.common import constants as lib_consts

            from octavia_loxilb_driver.common import status_pusher

            status_pusher.push_lb_status(
                load_balancer_id, provisioning_status=lib_consts.ERROR
            )
            return None

    def get_loadbalancer_id_for_pool(self, pool_id):
        """Resolve the parent load-balancer id for a pool (bug #12 lock helper).

        octavia-lib's Member/HealthMonitor data models expose only ``pool_id``
        (no ``loadbalancer_id``), so the member/HM RPC endpoints cannot read the
        parent LB id from the intent the way listener/pool can. This resolves it
        from the Octavia DB so the per-LB serialization lock keys on the real LB
        id. Returns None if pool_id is falsy or the pool is not found (the caller
        decides whether to proceed without the per-LB lock).
        """
        if not pool_id:
            return None
        try:
            pool = self._repo_get(self._pool_repo, pool_id)
        except Exception:
            LOG.exception(
                "loxilb: failed to resolve loadbalancer_id for pool %s", pool_id
            )
            return None
        return getattr(pool, "load_balancer_id", None) if pool else None

    def _run_with_listener(
        self, flow, store, lb_id, resource_type, resource_id, operation,
        parent_listener_ids=None, parent_pool_id=None, child_ids=None,
        resource_operating_status="ONLINE",
    ):
        """Load and run a TaskFlow engine with a LoxiLBStatusListener attached.

        The listener observes flow-level SUCCESS / FAILURE / REVERTED events
        and pushes the appropriate terminal status via ``status_pusher`` (D-49
        / CONTRACT-05).  The listener is started before the engine run and
        stopped in a ``finally`` block so it is always cleaned up.

        Pitfall 3 invariant: the listener swallows push failures internally —
        exceptions from the listener do NOT propagate here.

        :param flow: TaskFlow flow instance to execute.
        :param store: Flow store dict (passed to taskflow_load).
        :param lb_id: Parent load-balancer UUID (used for parent LB status
            pushes by the listener).
        :param resource_type: Resource type string — one of 'loadbalancer',
            'listener', 'pool', 'member', 'healthmonitor'.
        :param resource_id: UUID of the specific resource being operated on.
        :param operation: Operation string — one of 'create', 'update',
            'delete'.  Controls the terminal status pushed on SUCCESS.
        """
        engine = self.taskflow_load(flow, store=store)
        # taskflow's base Listener exposes register()/deregister() and the
        # context-manager protocol (__enter__ -> register, __exit__ ->
        # deregister) — there is no start()/stop().  Use the `with` form so the
        # listener is attached for the engine run and always detached after,
        # even on exception.  Pitfall 3 invariant: the listener swallows push
        # failures internally, so exceptions here only come from engine.run().
        with LoxiLBStatusListener(
            engine,
            lb_id=lb_id,
            resource_type=resource_type,
            resource_id=resource_id,
            operation=operation,
            parent_listener_ids=parent_listener_ids,
            parent_pool_id=parent_pool_id,
            child_ids=child_ids,
            resource_operating_status=resource_operating_status,
        ):
            engine.run()

    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_load_balancer(
        self, load_balancer_id, vip_subnet_id, flavor=None,
        availability_zone=None,
    ):
        """Creates a load balancer.

        :param load_balancer_id: ID of the load balancer to create
        :param flavor: Optional EXPANDED flavor metadata dict. The per-LB
            ``loadbalancer_topology`` (HA-AS-01) is read from here to select
            SINGLE vs ACTIVE_STANDBY PER-LB (Pitfall 4) — NOT the cloud-wide
            ``CONF.loxilb.default_topology``.
        :param availability_zone: Optional EXPANDED availability-zone metadata
            dict (D-09), threaded to the strategy's pair bootstrap for
            anti-affinity placement (opt-in; None is the common case).
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        LOG.info("Controller worker processing create request for load balancer %s", load_balancer_id)
        lb = self._repo_get(self._lb_repo, load_balancer_id)
        if not lb:
            LOG.warning('Failed to fetch load balancer %s from DB. Retrying for up to '
                       '60 seconds.', load_balancer_id)
            raise db_exceptions.NoResultFound

        # Pitfall 4: the PER-LB flavor topology wins; the global
        # CONF.loxilb.default_topology is only the fallback. A per-LB
        # `--flavor active-standby` must reach the A/S path even when the cloud
        # default is SINGLE (and vice-versa).
        topology = (
            (flavor or {}).get("loadbalancer_topology")
            or CONF.loxilb.default_topology
            or "SINGLE"
        )

        # EXT-04 wire-in (Phase 11, Pitfall 1 / Open Q1): in external mode the
        # cluster pre-exists, so there is NO VM provisioning (D-01: external
        # boots no driver VM) — but ExternalClusterStrategy.bootstrap() holds
        # the cross-tenant VIP:port:proto collision check (_check_vip_collision
        # inside with_lb_locked, the EXT-04 isolation control). That check was
        # previously dormant on the live external create path (bootstrap was
        # gated on amphora_style only). Call bootstrap() here BEFORE the CRUD
        # flow so a colliding VIP is REJECTED (ERROR push), not silently
        # accepted. CRITICAL: no pair_bootstrap / image_id / Nova VM path — the
        # A/S role-reporting is owned by provisioning (D-07) + the cistate
        # poller, not by create-time bootstrap.
        if (
            self._strategy is not None
            and CONF.loxilb.deployment_topology == "external"
        ):
            lb_intent = self._build_lb_intent_or_error(lb, load_balancer_id)
            if lb_intent is None:
                return

            try:
                # EXT-04: per-listener collision check under lock. Raises
                # UnsupportedOptionError on a cross-tenant overlapping
                # VIP:port:proto (external_cluster.py:142-190).
                self._strategy.bootstrap(lb_intent)
            except Exception as exc:
                LOG.error(
                    "loxilb: external bootstrap (EXT-04) failed lb=%s: %s",
                    load_balancer_id,
                    exc,
                )
                from octavia_lib.common import constants as lib_consts

                from octavia_loxilb_driver.common import status_pusher

                status_pusher.push_lb_status(
                    load_balancer_id, provisioning_status=lib_consts.ERROR
                )
                return

        # A6 wire-in: AmphoraStyleStrategy.bootstrap() provisions the LoxiLB VM
        # before CRUD flows run.
        elif (
            self._strategy is not None
            and CONF.loxilb.deployment_topology == "amphora_style"
        ):
            lb_intent = self._build_lb_intent_or_error(lb, load_balancer_id)
            if lb_intent is None:
                return

            try:
                if topology == "ACTIVE_STANDBY":
                    # A/S path (HA-AS-01): provision a driver-managed 2-VM HA
                    # pair. pair_bootstrap ships in 09-04; reference it here so
                    # the per-LB A/S flavor reaches the pair-bootstrap branch.
                    # Guard for the interim where the strategy has not yet grown
                    # the method (09-02 ships before 09-04) — log a clear
                    # NotImplemented rather than crashing the create.
                    pair_bootstrap = getattr(
                        self._strategy, "pair_bootstrap", None
                    )
                    if pair_bootstrap is None:
                        raise NotImplementedError(
                            "AmphoraStyleStrategy.pair_bootstrap is not yet "
                            "available (ships in 09-04); cannot bootstrap "
                            f"ACTIVE_STANDBY pair for lb={load_balancer_id}"
                        )
                    pair_bootstrap(lb_intent, availability_zone)
                else:
                    self._strategy.bootstrap(lb_intent)
            except Exception as exc:
                LOG.error(
                    "loxilb: bootstrap failed lb=%s: %s", load_balancer_id, exc
                )
                from octavia_lib.common import constants as lib_consts

                from octavia_loxilb_driver.common import status_pusher

                status_pusher.push_lb_status(
                    load_balancer_id, provisioning_status=lib_consts.ERROR
                )
                return

        try:
            self._run_with_listener(
                self._lb_flows.get_create_load_balancer_flow(
                    topology=topology,
                    listeners=lb.listeners,
                    pools=lb.pools
                ),
                store={
                    constants.LOADBALANCER: lb,
                    constants.FLAVOR: flavor,
                    'topology': topology,
                    constants.VIP_SUBNET_ID: vip_subnet_id,
                },
                lb_id=load_balancer_id,
                resource_type="loadbalancer",
                resource_id=load_balancer_id,
                operation="create",
                # Bug #48 (B2): a disabled-created LB (admin_state_up=False, i.e.
                # lb.enabled is False) must report operating_status=OFFLINE, not
                # the default ONLINE. case-9a is no longer gate-rejected (that
                # synchronous raise leaked the octavia VIP port); instead we
                # provision the LB and push OFFLINE so octavia-tempest's
                # LoadBalancerScenarioTest (asserts OFFLINE while disabled) passes
                # and octavia's normal delete frees the VIP port.
                resource_operating_status=_operating_status_on_success(
                    "loadbalancer", lb
                ),
            )

        except Exception:
            LOG.exception("Failed to create load balancer %s", load_balancer_id)
            # Update status to ERROR in DB as well (belt-and-suspenders alongside listener push)
            self._repo_update(
                self._lb_repo,
                load_balancer_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_load_balancer(self, load_balancer_id, cascade=False):
        """Deletes a load balancer.
        :param load_balancer_id: ID of the load balancer to delete
        :param cascade: If True, delete all child objects
        :returns: None
        """
        lb = self._repo_get(self._lb_repo, load_balancer_id)
        LOG.info(
            "loxilb: delete_load_balancer %s cascade=%s fetched lb=%s prov=%s",
            load_balancer_id,
            cascade,
            lb is not None,
            getattr(lb, "provisioning_status", None),
        )
        # Bug #21: every task in the delete flow requires LOADBALANCER; a None
        # here crashes the flow and wedges the LB in PENDING_DELETE forever.
        # If the row is already gone, the delete is a no-op success — push
        # DELETED so the driver-agent finalises the row and return.
        if lb is None:
            LOG.warning(
                "loxilb: delete_load_balancer %s: LB row not found; pushing "
                "DELETED and skipping flow (idempotent)",
                load_balancer_id,
            )
            from octavia_loxilb_driver.common import status_pusher

            status_pusher.push_lb_status(load_balancer_id, "DELETED")
            return

        # Bug #22: the flow's direct DB writes were removed (they deadlocked),
        # so the driver-agent push must report the whole cascade subtree DELETED.
        # Collect descendant IDs from the loaded LB graph.
        child_ids: dict[str, list] = {
            "listeners": [], "pools": [], "members": [], "healthmonitors": []
        }
        if cascade:
            for listener in (lb.listeners or []):
                child_ids["listeners"].append(listener.id)
            for pool in (lb.pools or []):
                child_ids["pools"].append(pool.id)
                for member in (pool.members or []):
                    child_ids["members"].append(member.id)
                if pool.health_monitor:
                    child_ids["healthmonitors"].append(pool.health_monitor.id)

        try:
            self._run_with_listener(
                self._lb_flows.get_delete_load_balancer_flow(cascade=cascade),
                store={
                    constants.LOADBALANCER: lb,
                    'cascade': cascade
                },
                lb_id=load_balancer_id,
                resource_type="loadbalancer",
                resource_id=load_balancer_id,
                operation="delete",
                child_ids=child_ids,
            )

            # Bug #23 + T-09-16: tear down the driver-managed LoxiLB Nova VM(s)
            # (symmetric to create_load_balancer's bootstrap/pair_bootstrap).
            # The delete flow only removes the loxilb service config + reports
            # DELETED; it does NOT delete the VM(s), so amphora_style LBs leaked
            # a VM per delete (c5.metal: 96 GB / 40 GB-per-VM -> "No valid host"
            # after a few iterations).
            #
            # Route on the PER-LB topology (the SAME _resolve_lb_topology helper
            # failover_load_balancer uses, NOT CONF.loxilb.default_topology):
            #   - ACTIVE_STANDBY -> pair_teardown(): deletes BOTH pair VMs, the
            #     shared VIP, AND the loxilb-as-{lb_id} anti-affinity server
            #     group. The single-node teardown()'s by-name matcher kills both
            #     VMs + the VIP but LEAVES the anti-affinity group behind, which
            #     failed drv-zero-leak-assert CHECK 4 (T-09-16).
            #   - SINGLE -> teardown(): single-VM teardown (unchanged behavior).
            # Both are best-effort (log a warning, never raise out of delete).
            if (
                self._strategy is not None
                and CONF.loxilb.deployment_topology == "amphora_style"
            ):
                try:
                    # teardown()/pair_teardown() both read only .id and
                    # .vip_port_id. Building a full LoadBalancer intent via
                    # from_octavia() raised a pydantic ValidationError at delete
                    # time (the ORM vip state differs from create), so pass a
                    # minimal carrier with exactly the two fields they need.
                    from types import SimpleNamespace

                    vip_port_id = getattr(
                        getattr(lb, "vip", None), "port_id", None
                    )
                    teardown_intent = SimpleNamespace(
                        id=load_balancer_id, vip_port_id=vip_port_id
                    )
                    topology = self._resolve_lb_topology(load_balancer_id)
                    if topology == "ACTIVE_STANDBY":
                        LOG.info(
                            "loxilb: worker.delete_load_balancer lb=%s "
                            "strategy=%s topology=%s -> pair_teardown "
                            "(both pair VMs + shared VIP + anti-affinity "
                            "group loxilb-as-%s)",
                            load_balancer_id,
                            type(self._strategy).__name__,
                            topology,
                            load_balancer_id,
                        )
                        self._strategy.pair_teardown(teardown_intent, cascade)
                    else:
                        self._strategy.teardown(teardown_intent, cascade)
                except Exception as exc:
                    LOG.warning(
                        "loxilb: VM teardown failed lb=%s (best-effort): %s",
                        load_balancer_id,
                        exc,
                    )

        except Exception:
            LOG.exception("Failed to delete load balancer %s", load_balancer_id)
            self._repo_update(
                self._lb_repo,
                load_balancer_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def update_load_balancer(self, load_balancer_id, load_balancer_updates):
        """Updates a load balancer.

        :param load_balancer_id: ID of the load balancer to update
        :param load_balancer_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            lb = self._get_db_obj_until_pending_update(
                self._lb_repo, load_balancer_id)
        except tenacity.RetryError as e:
            LOG.warning('Load balancer did not go into %s in 60 seconds. '
                       'This either due to an in-progress Octavia upgrade '
                       'or an overloaded and failing database. Assuming '
                       'an upgrade is in progress and continuing.',
                       constants.PENDING_UPDATE)
            lb = e.last_attempt.result()

        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._lb_flows.get_update_load_balancer_flow(topology),
                store={
                    constants.LOADBALANCER: lb,
                    constants.UPDATE_DICT: load_balancer_updates
                },
                lb_id=load_balancer_id,
                resource_type="loadbalancer",
                resource_id=load_balancer_id,
                operation="update",
            )

        except Exception:
            LOG.exception("Failed to update load balancer %s", load_balancer_id)
            self._repo_update(
                self._lb_repo,
                load_balancer_id,
                provisioning_status=constants.ERROR
            )
            raise

    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_listener(self, listener_id):
        """Creates a listener.

        :param listener_id: ID of the listener to create
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        listener = self._repo_get(self._listener_repo, listener_id)
        if not listener:
            LOG.warning('Failed to fetch listener %s from DB. Retrying for up to '
                       '60 seconds.', listener_id)
            raise db_exceptions.NoResultFound

        load_balancer = listener.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode.
        load_balancer = self._attach_flavor_metadata(load_balancer)
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._listener_flows.get_create_listener_flow(topology),
                store={
                    constants.LOADBALANCER: load_balancer,
                    constants.LISTENER: listener
                },
                lb_id=load_balancer.id,
                resource_type="listener",
                resource_id=listener_id,
                operation="create",
                resource_operating_status=_operating_status_on_success(
                    "listener", listener),
            )

        except Exception:
            LOG.exception("Failed to create listener %s", listener_id)
            self._repo_update(
                self._listener_repo,
                listener_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_listener(self, listener_id):
        """Deletes a listener.

        :param listener_id: ID of the listener to delete
        :returns: None
        """
        LOG.info("Controller worker processing delete request for listener %s", listener_id)
        
        try:
            # Try to get the listener from the database (#40: context-managed
            # session so the connection is returned to the pool deterministically)
            try:
                with db_apis.get_session() as session:
                    listener = self._listener_repo.get(session, id=listener_id)
                load_balancer = listener.load_balancer
                LOG.info("Found listener %s for loadbalancer %s", listener_id, load_balancer.id)
            except db_exceptions.NoResultFound:
                LOG.warning(
                    "Listener %s not found in database - may have been already deleted. "
                    "D-60 Stage C: orphan-cleanup via ResourceMapper removed; "
                    "skipping LoxiLB-side cleanup for this orphan. "
                    "Phase 4 ARCH-02 will re-implement via ResourceMappingStore.",
                    listener_id,
                )
                return
            
            # If we get here, we found the listener in the database
            topology = CONF.loxilb.default_topology or 'SINGLE'
            
            self._run_with_listener(
                self._listener_flows.get_delete_listener_flow(topology),
                store={
                    constants.LOADBALANCER: load_balancer,
                    constants.LISTENER: listener
                },
                lb_id=load_balancer.id,
                resource_type="listener",
                resource_id=listener_id,
                operation="delete",
            )
            LOG.info("Successfully deleted listener %s via taskflow", listener_id)

        except Exception as e:
            LOG.exception("Failed to delete listener %s: %s", listener_id, str(e))
            try:
                self._repo_update(
                    self._listener_repo,
                    listener_id,
                    provisioning_status=constants.ERROR
                )
            except Exception as update_ex:
                LOG.warning("Could not update listener status to ERROR: %s", str(update_ex))
            raise

    def update_listener(self, listener_id, listener_updates):
        """Updates a listener.

        :param listener_id: ID of the listener to update
        :param listener_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            listener = self._get_db_obj_until_pending_update(
                self._listener_repo, listener_id)
        except tenacity.RetryError as e:
            LOG.warning('Listener did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            listener = e.last_attempt.result()

        load_balancer = listener.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._listener_flows.get_update_listener_flow(topology),
                store={
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer,
                    constants.UPDATE_DICT: listener_updates
                },
                lb_id=load_balancer.id,
                resource_type="listener",
                resource_id=listener_id,
                operation="update",
                resource_operating_status=_operating_status_on_success(
                    "listener", listener, listener_updates),
            )

        except Exception:
            LOG.exception("Failed to update listener %s", listener_id)
            self._repo_update(
                self._listener_repo,
                listener_id,
                provisioning_status=constants.ERROR
            )
            raise

    # Pool operations
    #
    # These methods follow the Octavia provider driver stateless pattern:
    # - No direct access to resource mapping cache.
    # - All resource relationships and metadata are managed by the controller/worker.
    # - The pool_driver only receives explicit resource objects via method arguments.
    # - The flow store injects pool, listeners, and load balancer objects for correct orchestration.
    #
    # This ensures statelessness, maintainability, and error-free orchestration for pool operations.
    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_pool(self, pool_id):
        """Creates a pool.

        :param pool_id: ID of the pool to create
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        pool = self._repo_get(self._pool_repo, pool_id)
        if not pool:
            LOG.warning('Failed to fetch pool %s from DB. Retrying for up to '
                       '60 seconds.', pool_id)
            raise db_exceptions.NoResultFound

        listeners = pool.listeners
        listener = listeners[0] if listeners else None
        load_balancer = pool.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode.
        load_balancer = self._attach_flavor_metadata(load_balancer)
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._pool_flows.get_create_pool_flow(topology),
                store={
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="pool",
                resource_id=pool_id,
                operation="create",
                # Bug #17: octavia-api locks the parent listener(s) too.
                parent_listener_ids=[ln.id for ln in listeners],
                resource_operating_status=_operating_status_on_success(
                    "pool", pool),
            )

        except Exception:
            LOG.exception("Failed to create pool %s", pool_id)
            self._repo_update(
                self._pool_repo,
                pool_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_pool(self, pool_id):
        """Deletes a pool.

        :param pool_id: ID of the pool to delete
        :returns: None
        """
        pool = self._repo_get(self._pool_repo, pool_id)
        load_balancer = pool.load_balancer
        listeners = pool.listeners
        listener = listeners[0] if listeners else None
        health_monitor = pool.health_monitor

        try:
            self._run_with_listener(
                self._pool_flows.get_delete_pool_flow(),
                store={
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer,
                    constants.HEALTH_MON: health_monitor
                },
                lb_id=load_balancer.id,
                resource_type="pool",
                resource_id=pool_id,
                operation="delete",
                # Bug #17 (delete path): octavia-api locks the parent listener(s)
                # too — reset them to ACTIVE or the next op 409s "immutable".
                parent_listener_ids=[ln.id for ln in listeners],
            )

        except Exception:
            LOG.exception("Failed to delete pool %s", pool_id)
            self._repo_update(
                self._pool_repo,
                pool_id,
                provisioning_status=constants.ERROR
            )
            raise

    def update_pool(self, pool_id, pool_updates):
        """Updates a pool.

        :param pool_id: ID of the pool to update
        :param pool_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            pool = self._get_db_obj_until_pending_update(
                self._pool_repo, pool_id)
        except tenacity.RetryError as e:
            LOG.warning('Pool did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            pool = e.last_attempt.result()

        listeners = pool.listeners
        listener = listeners[0] if listeners else None
        load_balancer = pool.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._pool_flows.get_update_pool_flow(topology),
                store={
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer,
                    constants.UPDATE_DICT: pool_updates
                },
                lb_id=load_balancer.id,
                resource_type="pool",
                resource_id=pool_id,
                operation="update",
                # Bug #17 (update path): reset the locked parent listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
                resource_operating_status=_operating_status_on_success(
                    "pool", pool, pool_updates),
            )

        except Exception:
            LOG.exception("Failed to update pool %s", pool_id)
            self._repo_update(
                self._pool_repo,
                pool_id,
                provisioning_status=constants.ERROR
            )
            raise

    # Member operations
    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_member(self, member_id, subnet_id=None, pool_id=None, loadbalancer_id=None):
        """Creates a pool member.

        :param member_id: ID of the member to create
        :param subnet_id: ID of the subnet where the member is located
        :param pool_id: ID of the pool
        :param loadbalancer_id: ID of the load balancer (optional, will be resolved from pool if not provided)
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        member = self._repo_get(self._member_repo, member_id)
        if not member:
            LOG.warning('Failed to fetch member %s from DB. Retrying for up to 60 seconds.', member_id)
            raise db_exceptions.NoResultFound

        # Resolve pool and loadbalancer from member or pool_id
        pool = member.pool if hasattr(member, 'pool') and member.pool else None
        if not pool and pool_id:
            pool = self._repo_get(self._pool_repo, pool_id)
        if not pool:
            LOG.error(f"Could not resolve pool for member {member_id} (pool_id={pool_id})")
            raise db_exceptions.NoResultFound

        listeners = pool.listeners
        load_balancer = pool.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode
        # on the AUTHORITATIVE member-add datapath POST (member_driver.py:560).
        load_balancer = self._attach_flavor_metadata(load_balancer)
        topology = CONF.loxilb.default_topology or 'SINGLE'

        # Resolve loadbalancer_id if not provided
        if not loadbalancer_id and load_balancer:
            loadbalancer_id = getattr(load_balancer, 'id', None)

        # If we're using management network and subnet_id is provided, ensure LoxiLB VM is attached
        # to the member's subnet for connectivity
        if CONF.loxilb.use_mgmt_network and subnet_id and loadbalancer_id:
            LOG.info(f"Ensuring LoxiLB VM for loadbalancer {loadbalancer_id} is attached to subnet {subnet_id}")
            try:
                # Get OpenStack connection
                conn = openstack_sdk_utils.get_openstack_connection()

                # Find the LoxiLB VM for this load balancer
                server = openstack_sdk_utils.get_loxilb_server_by_lb_id(conn, loadbalancer_id)

                if server:
                    # Get the network_id from the subnet_id
                    subnet = conn.network.get_subnet(subnet_id)
                    if not subnet:
                        LOG.error(f"Could not find subnet {subnet_id}")
                        raise Exception(f"Subnet {subnet_id} not found")
                    
                    network_id = subnet.network_id
                    LOG.info(f"Resolved network_id {network_id} from subnet_id {subnet_id}")
                    
                    # Check if the VM is already attached to this network
                    is_attached = False
                    for interface in conn.compute.server_interfaces(server.id):
                        if interface.net_id == network_id:
                            LOG.info(f"LoxiLB VM is already attached to network {network_id} (subnet {subnet_id})")
                            is_attached = True
                            break

                    # If not attached, attach it
                    if not is_attached:
                        LOG.info(f"Creating port on subnet {subnet_id} for LoxiLB VM {server.id}")
                        
                        # Create a port with specific subnet to ensure IP assignment
                        port_name = f"loxilb-member-port-{loadbalancer_id}-{subnet_id[:8]}"
                        port = conn.network.create_port(
                            name=port_name,
                            network_id=network_id,
                            fixed_ips=[{"subnet_id": subnet_id}],
                            device_owner="compute:nova"
                        )
                        LOG.info(f"Created port {port.id} with IP {port.fixed_ips[0]['ip_address']} on subnet {subnet_id}")
                        
                        # Attach the port to the server
                        LOG.info(f"Attaching port {port.id} to LoxiLB VM {server.id}")
                        interface = openstack_sdk_utils.attach_port_to_server(conn, server.id, port.id)

                        # Verify the attachment was successful
                        if openstack_sdk_utils.verify_interface_attached(conn, server.id, network_id):
                            LOG.info(f"Verified LoxiLB VM successfully attached to network {network_id} (subnet {subnet_id})")
                            
                            # Configure network interface using LoxiLB API (secure, no SSH required)
                            # Get the management IP of the LoxiLB server for API access
                            mgmt_ip = openstack_sdk_utils.get_server_ip(server)
                            if mgmt_ip:
                                LOG.info(f"Configuring network interface on LoxiLB VM {server.id} via API at {mgmt_ip}")
                                
                                # Get subnet information for IP configuration
                                subnet = conn.network.get_subnet(subnet_id)
                                if subnet:
                                    # #36(II)/(IV): if the LB VIP lives on THIS
                                    # subnet, also assign it on the loxilb data
                                    # NIC and program a default route via the
                                    # subnet gateway, so VIP traffic reaches
                                    # loxilb and fullnat/snat returns are
                                    # routable. (Same-subnet topology proven
                                    # live; cross-subnet validated by the gate.)
                                    vip_on_subnet = None
                                    gw_on_subnet = None
                                    try:
                                        vip_addr = getattr(
                                            getattr(load_balancer, "vip", None),
                                            "ip_address",
                                            None,
                                        )
                                        if vip_addr and subnet.cidr and (
                                            ipaddress.ip_address(vip_addr)
                                            in ipaddress.ip_network(subnet.cidr, strict=False)
                                        ):
                                            vip_on_subnet = vip_addr
                                            gw_on_subnet = getattr(subnet, "gateway_ip", None)
                                            LOG.info(
                                                f"VIP {vip_addr} is on subnet {subnet_id}; "
                                                f"will plumb VIP + default route via {gw_on_subnet}"
                                            )
                                    except Exception as _vip_e:
                                        LOG.warning(
                                            f"Could not evaluate VIP placement on subnet "
                                            f"{subnet_id}: {_vip_e}"
                                        )

                                    # Configure interface using LoxiLB API with MAC address mapping
                                    success = loxilb_network_config.configure_loxilb_interface(
                                        loxilb_ip=mgmt_ip,
                                        openstack_port=port,
                                        subnet_info=subnet,
                                        api_port=loxilb_constants.DEFAULT_API_PORT,
                                        vip_address=vip_on_subnet,
                                        gateway_ip=gw_on_subnet,
                                    )
                                    
                                    if success:
                                        LOG.info(f"Successfully configured interface via LoxiLB API on {mgmt_ip}")
                                        # CR-09: replaced blocking time.sleep(5) with a short
                                        # tenacity-based wait so the RPC executor thread is not
                                        # held for a hard 5-second window.
                                        @tenacity.retry(
                                            wait=tenacity.wait_fixed(1),
                                            stop=tenacity.stop_after_attempt(5),
                                            reraise=False,
                                        )
                                        def _wait_interface_ready():
                                            if not network_utils.verify_interface_operational(
                                                conn, server.id, subnet_id
                                            ):
                                                raise RuntimeError("interface not ready")

                                        try:
                                            _wait_interface_ready()
                                            LOG.info(f"Interface on subnet {subnet_id} is operational after configuration")
                                        except Exception:
                                            LOG.warning(f"Interface on subnet {subnet_id} not ready after 5 attempts; continuing")
                                    else:
                                        LOG.warning(f"Failed to configure interface via LoxiLB API on {mgmt_ip}, but continuing")
                                else:
                                    LOG.error(f"Could not get subnet information for {subnet_id}")
                            else:
                                LOG.warning(f"Could not determine management IP for LoxiLB VM {server.id}")
                            
                            # First verify basic network connectivity
                            if network_utils.verify_interface_operational(conn, server.id, subnet_id):
                                LOG.info(f"Verified basic network connectivity on subnet {subnet_id} is operational")

                                # Then verify LoxiLB API is accessible through this interface
                                # Use the default LoxiLB API port (11111) or configure as needed
                                if network_utils.verify_loxilb_interface_operational(conn, server.id, subnet_id, loadbalancer_id, api_port=loxilb_constants.DEFAULT_API_PORT):
                                    LOG.info(f"Verified LoxiLB API is accessible through subnet {subnet_id}")
                                else:
                                    LOG.warning(f"LoxiLB API is not accessible through subnet {subnet_id}, but continuing with member creation")
                            else:
                                LOG.warning(f"Network connectivity on subnet {subnet_id} could not be verified, but continuing with member creation")
                        else:
                            LOG.warning(f"Could not verify LoxiLB VM attachment to subnet {subnet_id}, but continuing")
                else:
                    LOG.warning(f"Could not find LoxiLB VM for loadbalancer {loadbalancer_id}")
            except Exception as e:
                LOG.error(f"Failed to attach LoxiLB VM to subnet {subnet_id}: {e}")
                # Continue with member creation even if attachment fails

        try:
            self._run_with_listener(
                self._member_flows.get_create_member_flow(topology),
                store={
                    constants.MEMBER: member,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer,
                    constants.POOL: pool
                },
                lb_id=load_balancer.id,
                resource_type="member",
                resource_id=member_id,
                operation="create",
                # Bug #17: octavia-api locks the parent pool + listener(s) too.
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
                resource_operating_status=_operating_status_on_success(
                    "member", member, pool=pool),
            )

        except Exception:
            LOG.exception("Failed to create member %s", member_id)
            self._repo_update(
                self._member_repo,
                member_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_member(self, member_id, subnet_id=None, loadbalancer_id=None):
        """Deletes a pool member.

        :param member_id: ID of the member to delete
        :param subnet_id: ID of the subnet where the member is located
        :param loadbalancer_id: ID of the load balancer
        :returns: None
        """
        member = self._repo_get(self._member_repo, member_id)
        pool = member.pool
        listeners = pool.listeners
        load_balancer = pool.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'
        
        # If we're using management network and subnet_id is provided, check if this is the last member
        # in this subnet and potentially detach the LoxiLB VM from the subnet
        if CONF.loxilb.use_mgmt_network and subnet_id and loadbalancer_id:
            LOG.info(f"Checking if member {member_id} is the last one in subnet {subnet_id}")
            try:
                # Check if there are other members in the same subnet.
                # #40: context-manage the session so the connection is returned
                # to the pool; the repo result is materialised into a list inside
                # the with-block so it can be used after the session closes.
                with db_apis.get_session() as session:
                    other_members = self._member_repo.get_all_by_pool(
                        session, pool_id=pool.id, subnet_id=subnet_id
                    )

                # Filter out the member we're deleting
                other_members = [m for m in other_members if m.id != member_id]

                # If this is the last member in the subnet, consider detaching the interface
                if not other_members:
                    LOG.info(f"Member {member_id} is the last one in subnet {subnet_id}, checking for other pools")

                    # Check if there are members in other pools using the same subnet
                    with db_apis.get_session() as session:
                        other_pool_members = self._member_repo.get_all(
                            session, subnet_id=subnet_id
                        )
                    other_pool_members = [m for m in other_pool_members if m.id != member_id]
                    
                    if not other_pool_members:
                        LOG.info(f"No other members in subnet {subnet_id}, considering detaching interface")
                        
                        # Get OpenStack connection
                        conn = openstack_sdk_utils.get_openstack_connection()
                        
                        # Find the LoxiLB VM for this load balancer
                        server = openstack_sdk_utils.get_loxilb_server_by_lb_id(conn, loadbalancer_id)
                        
                        if server:
                            # CR-03: resolve network_id from subnet_id first (mirroring create_member).
                            # interface.net_id is a Neutron *network* UUID, not a subnet UUID.
                            detach_network_id = None
                            subnet_obj = conn.network.get_subnet(subnet_id)
                            if subnet_obj:
                                detach_network_id = subnet_obj.network_id
                            else:
                                LOG.warning(
                                    "Could not find subnet %s for interface detach; skipping",
                                    subnet_id,
                                )

                            if detach_network_id:
                                # Find the interface for this network
                                for interface in conn.compute.server_interfaces(server.id):
                                    if interface.net_id == detach_network_id:
                                        # Don't detach if it's the management network
                                        if detach_network_id != CONF.loxilb.mgmt_network_id:
                                            LOG.info(
                                                f"Detaching LoxiLB VM from network {detach_network_id} "
                                                f"(resolved from subnet {subnet_id})"
                                            )
                                            try:
                                                openstack_sdk_utils.detach_interface_from_server(
                                                    conn, server.id, interface.id
                                                )
                                                if openstack_sdk_utils.verify_interface_detached(
                                                    conn, server.id, interface.id
                                                ):
                                                    LOG.info(
                                                        f"Verified interface {interface.id} was "
                                                        "successfully detached"
                                                    )
                                                else:
                                                    LOG.warning(
                                                        f"Could not verify interface {interface.id} was detached"
                                                    )
                                            except exceptions.NetworkOperationException as e:
                                                LOG.error(
                                                    f"Failed to detach interface after retries: {e}"
                                                )
                                        else:
                                            LOG.info("Not detaching management network interface")
                                        break
                        else:
                            LOG.warning(f"Could not find LoxiLB VM for loadbalancer {loadbalancer_id}")
            except Exception as e:
                LOG.error(f"Failed to check/detach LoxiLB VM from subnet {subnet_id}: {e}")
                # Continue with member deletion even if detachment fails

        try:
            self._run_with_listener(
                self._member_flows.get_delete_member_flow(topology),
                store={
                    constants.MEMBER: member,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer,
                    constants.POOL: pool
                },
                lb_id=load_balancer.id,
                resource_type="member",
                resource_id=member_id,
                operation="delete",
                # Bug #17 (delete path): reset the locked parent pool + listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
            )

        except Exception:
            LOG.exception("Failed to delete member %s", member_id)
            self._repo_update(
                self._member_repo,
                member_id,
                provisioning_status=constants.ERROR
            )
            raise

    def update_member(self, member_id, member_updates):
        """Updates a pool member.

        :param member_id: ID of the member to update
        :param member_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            member = self._get_db_obj_until_pending_update(
                self._member_repo, member_id)
        except tenacity.RetryError as e:
            LOG.warning('Member did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            member = e.last_attempt.result()

        pool = member.pool
        listeners = pool.listeners
        load_balancer = pool.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode.
        load_balancer = self._attach_flavor_metadata(load_balancer)
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._member_flows.get_update_member_flow(topology),
                store={
                    constants.MEMBER: member,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer,
                    constants.POOL: pool,
                    constants.UPDATE_DICT: member_updates
                },
                lb_id=load_balancer.id,
                resource_type="member",
                resource_id=member_id,
                operation="update",
                # Bug #17 (update path): reset the locked parent pool + listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
                resource_operating_status=_operating_status_on_success(
                    "member", member, member_updates, pool=pool),
            )

        except Exception:
            LOG.exception("Failed to update member %s", member_id)
            self._repo_update(
                self._member_repo,
                member_id,
                provisioning_status=constants.ERROR
            )
            raise

    def batch_update_members(self, old_member_ids, new_member_ids, updated_members):
        """Batch update pool members.

        :param old_member_ids: List of member IDs to delete
        :param new_member_ids: List of member IDs to create
        :param updated_members: List of member update dicts
        :returns: None
        """
        # Get member objects (#40: each via the context-managed _repo_get helper
        # so every session is returned to the pool)
        old_members = [self._repo_get(self._member_repo, mid)
                       for mid in old_member_ids]
        new_members = [self._repo_get(self._member_repo, mid)
                       for mid in new_member_ids]

        if old_members:
            pool = old_members[0].pool
        elif new_members:
            pool = new_members[0].pool
        else:
            # Updated members case
            updated_member_ids = [m.get('id') for m in updated_members]
            updated_member_models = [
                self._repo_get(self._member_repo, mid)
                for mid in updated_member_ids
            ]
            pool = updated_member_models[0].pool

        listeners = pool.listeners
        load_balancer = pool.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode.
        load_balancer = self._attach_flavor_metadata(load_balancer)
        try:
            # The local MemberFlows.get_batch_update_members_flow contract is
            # (pool_id, members) — the earlier (old, new, updated, topology) call
            # was written against the upstream octavia signature and would
            # TypeError at runtime. Pass the pool id and the member models being
            # created/updated in this batch.
            self._run_with_listener(
                self._member_flows.get_batch_update_members_flow(
                    pool.id, new_members
                ),
                store={
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer,
                    constants.POOL: pool
                },
                lb_id=load_balancer.id,
                resource_type="pool",
                resource_id=pool.id,
                operation="update",
                # Bug #17: batch member update is a pool-level op; reset the
                # locked parent listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
            )

        except Exception:
            LOG.exception("Failed to batch update members")
            self._repo_update(
                self._pool_repo,
                pool.id,
                provisioning_status=constants.ERROR
            )
            raise

    def member_batch_update(self, pool_id, members):
        """Reconcile pool members from a full desired-state list (CONTRACT-06).

        CR-01 fix: this is the method called by ``Endpoints.member_batch_update``
        which in turn is dispatched from ``provider_driver.member_batch_update``
        via RPC cast with ``pool_id`` + ``members`` (full desired-state list).

        The method derives the old/new/updated split from the DB and the
        desired list, then delegates to ``batch_update_members`` which runs
        the TaskFlow ``get_batch_update_members_flow``.

        :param pool_id: Octavia pool UUID.
        :param members: Full desired-state list of member dicts (Octavia shape)
            as supplied by the provider's CONTRACT-06 implementation.
        :returns: None
        """
        pool = self._repo_get(self._pool_repo, pool_id)
        if not pool:
            LOG.error("member_batch_update: pool %s not found", pool_id)
            return

        # Derive old/new/updated sets from DB vs desired list.
        existing_members = pool.members or []
        existing_ids = {m.id for m in existing_members}
        desired_ids = {m.get('id') for m in members if m.get('id')}

        old_member_ids = list(existing_ids - desired_ids)
        new_member_ids = list(desired_ids - existing_ids)
        updated_members = [m for m in members if m.get('id') in (desired_ids & existing_ids)]

        LOG.info(
            "loxilb: member_batch_update pool=%s old=%d new=%d updated=%d",
            pool_id,
            len(old_member_ids),
            len(new_member_ids),
            len(updated_members),
        )
        self.batch_update_members(old_member_ids, new_member_ids, updated_members)

    # Health Monitor operations
    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_health_monitor(self, health_monitor_id):
        """Creates a health monitor.

        :param health_monitor_id: ID of the health monitor to create
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        health_mon = self._repo_get(self._health_mon_repo, health_monitor_id)
        if not health_mon:
            LOG.warning('Failed to fetch health monitor %s from DB. Retrying for up to '
                       '60 seconds.', health_monitor_id)
            raise db_exceptions.NoResultFound

        pool = health_mon.pool
        listeners = pool.listeners
        pool.health_monitor = health_mon
        load_balancer = pool.load_balancer
        # D-01: expand flavor_id -> metadata dict so sub-drivers resolve vip_mode.
        load_balancer = self._attach_flavor_metadata(load_balancer)
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._health_monitor_flows.get_create_health_monitor_flow(topology),
                store={
                    # Bug #19: the driver's HM tasks bind the store by the
                    # param name 'health_monitor' (not octavia's amphora
                    # 'health_mon' = constants.HEALTH_MON), so the store key
                    # must match or the flow fails with MissingDependencies.
                    "health_monitor": health_mon,
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="healthmonitor",
                resource_id=health_monitor_id,
                operation="create",
                # Bug #17: octavia-api locks the parent pool + listener(s) too.
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
                resource_operating_status=_operating_status_on_success(
                    "healthmonitor", health_mon),
            )

        except Exception:
            LOG.exception("Failed to create health monitor %s", health_monitor_id)
            self._repo_update(
                self._health_mon_repo,
                health_monitor_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_health_monitor(self, health_monitor_id):
        """Deletes a health monitor.

        :param health_monitor_id: ID of the health monitor to delete
        :returns: None
        """
        health_mon = self._repo_get(self._health_mon_repo, health_monitor_id)
        pool = health_mon.pool
        listeners = pool.listeners
        load_balancer = pool.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._health_monitor_flows.get_delete_health_monitor_flow(topology),
                store={
                    # Bug #19: the driver's HM tasks bind the store by the
                    # param name 'health_monitor' (not octavia's amphora
                    # 'health_mon' = constants.HEALTH_MON), so the store key
                    # must match or the flow fails with MissingDependencies.
                    "health_monitor": health_mon,
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="healthmonitor",
                resource_id=health_monitor_id,
                operation="delete",
                # Bug #17 (delete path): reset the locked parent pool + listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
            )

        except Exception:
            LOG.exception("Failed to delete health monitor %s", health_monitor_id)
            self._repo_update(
                self._health_mon_repo,
                health_monitor_id,
                provisioning_status=constants.ERROR
            )
            raise

    # CR-06: first update_health_monitor definition removed (duplicate; Python
    # silently used the second definition at lines 1276+). The second definition
    # is the authoritative survivor.

    # L7 Policy operations
    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_l7policy(self, l7policy_id):
        """Creates an L7 policy.

        :param l7policy_id: ID of the L7 policy to create
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        l7policy = self._repo_get(self._l7policy_repo, l7policy_id)
        if not l7policy:
            LOG.warning('Failed to fetch L7 policy %s from DB. Retrying for up to '
                       '60 seconds.', l7policy_id)
            raise db_exceptions.NoResultFound

        listener = l7policy.listener
        load_balancer = listener.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._l7policy_flows.get_create_l7policy_flow(topology),
                store={
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7policy_id,
                operation="create",
            )

        except Exception:
            LOG.exception("Failed to create L7 policy %s", l7policy_id)
            self._repo_update(
                self._l7policy_repo,
                l7policy_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_l7policy(self, l7policy_id):
        """Deletes an L7 policy.

        :param l7policy_id: ID of the L7 policy to delete
        :returns: None
        """
        l7policy = self._repo_get(self._l7policy_repo, l7policy_id)
        listener = l7policy.listener
        load_balancer = listener.load_balancer

        try:
            self._run_with_listener(
                self._l7policy_flows.get_delete_l7policy_flow(cascade=True),
                store={
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7policy_id,
                operation="delete",
            )

        except Exception:
            LOG.exception("Failed to delete L7 policy %s", l7policy_id)
            self._repo_update(
                self._l7policy_repo,
                l7policy_id,
                provisioning_status=constants.ERROR
            )
            raise

    def update_l7policy(self, l7policy_id, l7policy_updates):
        """Updates an L7 policy.

        :param l7policy_id: ID of the L7 policy to update
        :param l7policy_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            l7policy = self._get_db_obj_until_pending_update(
                self._l7policy_repo, l7policy_id)
        except tenacity.RetryError as e:
            LOG.warning('L7 policy did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            l7policy = e.last_attempt.result()

        listener = l7policy.listener
        load_balancer = listener.load_balancer

        try:
            self._run_with_listener(
                self._l7policy_flows.get_update_l7policy_flow(),
                store={
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer,
                    constants.UPDATE_DICT: l7policy_updates
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7policy_id,
                operation="update",
            )

        except Exception:
            LOG.exception("Failed to update L7 policy %s", l7policy_id)
            self._repo_update(
                self._l7policy_repo,
                l7policy_id,
                provisioning_status=constants.ERROR
            )
            raise

    # L7 Rule operations
    @tenacity.retry(
        retry=tenacity.retry_if_exception_type(db_exceptions.NoResultFound),
        wait=tenacity.wait_incrementing(
            RETRY_INITIAL_DELAY, RETRY_BACKOFF, RETRY_MAX),
        stop=tenacity.stop_after_attempt(RETRY_ATTEMPTS))
    def create_l7rule(self, l7rule_id):
        """Creates an L7 rule.

        :param l7rule_id: ID of the L7 rule to create
        :returns: None
        :raises NoResultFound: Unable to find the object
        """
        l7rule = self._repo_get(self._l7rule_repo, l7rule_id)
        if not l7rule:
            LOG.warning('Failed to fetch L7 rule %s from DB. Retrying for up to '
                       '60 seconds.', l7rule_id)
            raise db_exceptions.NoResultFound

        l7policy = l7rule.l7policy
        listener = l7policy.listener
        load_balancer = listener.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._l7rule_flows.get_create_l7rule_flow(topology),
                store={
                    constants.L7RULE: l7rule,
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7rule_id,
                operation="create",
            )

        except Exception:
            LOG.exception("Failed to create L7 rule %s", l7rule_id)
            self._repo_update(
                self._l7rule_repo,
                l7rule_id,
                provisioning_status=constants.ERROR,
                operating_status=constants.ERROR
            )
            raise

    def delete_l7rule(self, l7rule_id):
        """Deletes an L7 rule.

        :param l7rule_id: ID of the L7 rule to delete
        :returns: None
        """
        l7rule = self._repo_get(self._l7rule_repo, l7rule_id)
        l7policy = l7rule.l7policy
        listener = l7policy.listener
        load_balancer = listener.load_balancer

        try:
            self._run_with_listener(
                self._l7rule_flows.get_delete_l7rule_flow(),
                store={
                    constants.L7RULE: l7rule,
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7rule_id,
                operation="delete",
            )

        except Exception:
            LOG.exception("Failed to delete L7 rule %s", l7rule_id)
            self._repo_update(
                self._l7rule_repo,
                l7rule_id,
                provisioning_status=constants.ERROR
            )
            raise

    def update_l7rule(self, l7rule_id, l7rule_updates):
        """Updates an L7 rule.

        :param l7rule_id: ID of the L7 rule to update
        :param l7rule_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            l7rule = self._get_db_obj_until_pending_update(
                self._l7rule_repo, l7rule_id)
        except tenacity.RetryError as e:
            LOG.warning('L7 rule did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            l7rule = e.last_attempt.result()

        l7policy = l7rule.l7policy
        listener = l7policy.listener
        load_balancer = listener.load_balancer

        try:
            self._run_with_listener(
                self._l7rule_flows.get_update_l7rule_flow(),
                store={
                    constants.L7RULE: l7rule,
                    constants.L7POLICY: l7policy,
                    constants.LISTENER: listener,
                    constants.LOADBALANCER: load_balancer,
                    constants.UPDATE_DICT: l7rule_updates
                },
                lb_id=load_balancer.id,
                resource_type="loadbalancer",
                resource_id=l7rule_id,
                operation="update",
            )

        except Exception:
            LOG.exception("Failed to update L7 rule %s", l7rule_id)
            self._repo_update(
                self._l7rule_repo,
                l7rule_id,
                provisioning_status=constants.ERROR
            )
            raise

    def update_health_monitor(self, health_monitor_id, health_monitor_updates):
        """Updates a health monitor.

        :param health_monitor_id: ID of the health monitor to update
        :param health_monitor_updates: Dict containing updated attributes
        :returns: None
        """
        try:
            health_mon = self._get_db_obj_until_pending_update(
                self._health_mon_repo, health_monitor_id)
        except tenacity.RetryError as e:
            LOG.warning('Health monitor did not go into %s in 60 seconds.',
                       constants.PENDING_UPDATE)
            health_mon = e.last_attempt.result()

        pool = health_mon.pool
        listeners = pool.listeners
        pool.health_monitor = health_mon
        load_balancer = pool.load_balancer
        topology = CONF.loxilb.default_topology or 'SINGLE'

        try:
            self._run_with_listener(
                self._health_monitor_flows.get_update_health_monitor_flow(topology),
                store={
                    # Bug #19: the driver's HM tasks bind the store by the
                    # param name 'health_monitor' (not octavia's amphora
                    # 'health_mon' = constants.HEALTH_MON), so the store key
                    # must match or the flow fails with MissingDependencies.
                    "health_monitor": health_mon,
                    constants.POOL: pool,
                    constants.LISTENERS: listeners,
                    constants.LOADBALANCER: load_balancer,
                    constants.UPDATE_DICT: health_monitor_updates
                },
                lb_id=load_balancer.id,
                resource_type="healthmonitor",
                resource_id=health_monitor_id,
                operation="update",
                # Bug #17 (update path): reset the locked parent pool + listener(s).
                parent_listener_ids=[ln.id for ln in listeners],
                parent_pool_id=pool.id,
                resource_operating_status=_operating_status_on_success(
                    "healthmonitor", health_mon, health_monitor_updates),
            )

        except Exception:
            LOG.exception("Failed to update health monitor %s", health_monitor_id)
            self._repo_update(
                self._health_mon_repo,
                health_monitor_id,
                provisioning_status=constants.ERROR
            )
            raise

    def failover_load_balancer(self, loadbalancer_id: str) -> None:
        """Failover a load balancer — TOPOLOGY-AWARE dispatch (CONTRACT-07 / D-07).

        Routes on the PER-LB topology (the SAME Pitfall-4 resolution
        create_load_balancer uses, NOT the cloud-wide
        ``CONF.loxilb.default_topology``):

        - **ACTIVE_STANDBY** -> ``self._strategy.failover_pair(loadbalancer_id)``
          (09-05, HA-AS-04): rebuild ONLY the dead node with identical HA
          identity; the surviving MASTER keeps serving traffic. Octavia's
          ``loadbalancer_failover`` API and the driver auto-heal loop converge on
          this SAME method (Pitfall 5).
        - **SINGLE** -> ``self._strategy.failover(loadbalancer_id)`` (Phase 04
          Plan 04-04b, GAP-LX-028): single-VM teardown-before-bootstrap +
          DB-replay of the listener/pool/member/HM tree + terminal ACTIVE/ONLINE.

        T-09-18 (self-inflicted outage): an A/S LB MUST NEVER hit the single-VM
        ``failover()`` — that tears down + rebuilds the (one) VM the matcher finds
        and DESTROYS the survivor, causing a FULL outage. The topology branch is
        the mitigation; ``_resolve_lb_topology`` degrades to the global default on
        any lookup failure so a transient error never mis-routes.

        - ``ExternalClusterStrategy.failover`` is a no-op returning None (the
          external LoxiLB cluster owns keepalived/BGP failover; the driver only
          reports role/status — Strand B).

        This handler is a thin delegator: it neither pushes status nor writes the
        DB (the chosen failover_pair/failover owns the single terminal push). The
        endpoint wrapper (``endpoints.loadbalancer_failover``) serializes per-LB
        via ``lockutils.lock`` and only logs + re-raises.

        :param loadbalancer_id: Octavia UUID of the LB to fail over.
        :raises octavia_lib.api.drivers.exceptions.DriverError: If the strategy
            does not support failover.
        """
        if self._strategy is None:
            LOG.warning(
                "loxilb: no strategy configured for failover lb=%s; "
                "treating as no-op (EXT-03 path)",
                loadbalancer_id,
            )
            return

        # Pitfall 4 / T-09-18: resolve the PER-LB topology (NOT the cloud-wide
        # CONF.loxilb.default_topology) — the SAME resolution create_load_balancer
        # uses. An ACTIVE_STANDBY LB MUST route to failover_pair (rebuild ONLY the
        # dead node, survivor preserved); routing it to the single-VM failover()
        # would tear down + rebuild the (one) VM the matcher finds and DESTROY the
        # survivor -> FULL OUTAGE, the opposite of A/S intent.
        topology = self._resolve_lb_topology(loadbalancer_id)
        if topology == "ACTIVE_STANDBY":
            chosen = "failover_pair"
            LOG.info(
                "loxilb: worker.failover_load_balancer lb=%s strategy=%s "
                "topology=%s -> %s (rebuild dead node; survivor preserved)",
                loadbalancer_id,
                type(self._strategy).__name__,
                topology,
                chosen,
            )
            self._strategy.failover_pair(loadbalancer_id)
        else:
            chosen = "failover"
            LOG.info(
                "loxilb: worker.failover_load_balancer lb=%s strategy=%s "
                "topology=%s -> %s (single-VM rebuild)",
                loadbalancer_id,
                type(self._strategy).__name__,
                topology,
                chosen,
            )
            self._strategy.failover(loadbalancer_id)

    def _resolve_lb_topology(self, loadbalancer_id):
        """Return the PER-LB topology ('SINGLE' | 'ACTIVE_STANDBY').

        Mirrors create_load_balancer's Pitfall-4 resolution but, because the
        failover handler receives only ``loadbalancer_id`` (no expanded flavor on
        the cast), it expands the LB's ``flavor_id`` from the Octavia DB:
        ``topology = flavor_metadata.get('loadbalancer_topology')
        or CONF.loxilb.default_topology or 'SINGLE'``.

        Defensive (degrade to the global default, never raise): a missing LB, a
        flavor-less LB, an unreadable flavor profile, or a DB error all fall back
        to ``CONF.loxilb.default_topology or 'SINGLE'`` so a transient lookup
        failure never mis-routes — and in particular never silently routes an
        unknown LB to the survivor-destroying single-VM path when the cloud
        default is ACTIVE_STANDBY.
        """
        default = None
        try:
            default = CONF.loxilb.default_topology
        except Exception:
            default = None
        default = default or "SINGLE"

        try:
            lb = self._repo_get(self._lb_repo, loadbalancer_id)
        except Exception:
            return default
        if lb is None:
            return default

        flavor_id = getattr(lb, "flavor_id", None)
        if not flavor_id:
            return default

        try:
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo

            flavor_repo = repo.FlavorRepository()
            with db_apis.get_session() as session:
                metadata = flavor_repo.get_flavor_metadata_dict(
                    session, flavor_id
                )
            topo = (metadata or {}).get("loadbalancer_topology")
            return topo or default
        except Exception as exc:
            LOG.debug(
                "loxilb: failover topology resolve fell back to default for "
                "lb=%s flavor=%s: %s",
                loadbalancer_id,
                flavor_id,
                exc,
            )
            return default

    def _attach_flavor_metadata(self, load_balancer):
        """Normalize load_balancer.flavor to the expanded per-LB flavor metadata
        dict so every sub-driver's isinstance(dict) vip_mode guard resolves the
        per-LB override (D-01). DB access stays in the controller-worker.

        Defensive: {} on no flavor_id / unreadable profile / DB error (incl.
        NoResultFound) — NEVER raises, so vip_mode degrades to global config.
        """
        if load_balancer is None:
            return load_balancer
        flavor_id = getattr(load_balancer, "flavor_id", None)
        metadata: dict = {}
        if flavor_id:
            try:
                from octavia.db import api as db_apis
                from octavia.db import repositories as repo

                with db_apis.get_session() as session:
                    metadata = (
                        repo.FlavorRepository().get_flavor_metadata_dict(
                            session, flavor_id
                        )
                        or {}
                    )
            except Exception as exc:
                LOG.debug(
                    "loxilb: flavor metadata resolve fell back to {} for "
                    "lb=%s flavor=%s: %s",
                    getattr(load_balancer, "id", None),
                    flavor_id,
                    exc,
                )
                metadata = {}
        load_balancer.flavor = metadata
        return load_balancer

    @tenacity.retry(
        retry=tenacity.retry_if_result(
            lambda obj: obj is None or getattr(obj, "provisioning_status", None) != "PENDING_UPDATE"
        ),
        wait=tenacity.wait_fixed(1),
        stop=tenacity.stop_after_attempt(60),
        reraise=True,
    )
    def _get_db_obj_until_pending_update(self, repo, obj_id):
        """Helper method to get database object until it's in PENDING_UPDATE state.

        WR-02: added tenacity retry so callers that catch tenacity.RetryError
        actually experience a retry loop rather than a single DB read.
        Retries for up to 60 seconds (1 s interval x 60 attempts).
        """
        return self._repo_get(repo, obj_id)