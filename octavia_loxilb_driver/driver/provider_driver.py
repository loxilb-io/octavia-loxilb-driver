# octavia_loxilb_driver/driver/provider_driver.py
"""Enhanced LoxiLB provider driver for Octavia with architectural fixes."""

import functools
import time
from collections.abc import Callable
from typing import Any, TypeVar, cast

import octavia_lib.api.drivers.exceptions as driver_exceptions
import oslo_messaging as messaging
import pydantic
from octavia_lib.api.drivers import provider_base as driver_lib
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import (
    config,
    constants,
    exceptions,
    status_pusher,
    utils,
)
from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.driver import (
    healthmonitor_driver,
    listener_driver,
    loadbalancer_driver,
    member_driver,
    pool_driver,
)
from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool
from octavia_loxilb_driver.schema.translators.gate import validate_loxilb_compatible

LOG = logging.getLogger(__name__)
CONF = cfg.CONF

F = TypeVar("F", bound=Callable[..., object])


def _translate_loxilb_exceptions(method: F) -> F:
    """Decorator: convert LoxiLB-internal exceptions to octavia_lib.api.drivers.exceptions at provider boundary (CONTRACT-09).

    Translation rules (order matters — LoxiLB internal types are DriverError subclasses):
    - LoxiLBResourceNotFoundException -> driver_exceptions.NotFound
    - LoxiLBResourceConflictException -> driver_exceptions.DriverError
      (octavia-lib has no Conflict type — only DriverError/NotFound/
      UnsupportedOptionError/NotImplementedError exist; live-confirmed 2026-06-01)
    - Any other LoxiLBDriverException subclass -> driver_exceptions.DriverError
    - pydantic.ValidationError (malformed intent model) -> driver_exceptions.DriverError (T-03-04a-01)
    - Pure octavia-lib types (UnsupportedOptionError not wrapping a LoxiLB exception) -> re-raised unchanged
    """
    @functools.wraps(method)
    def wrapper(*args: object, **kwargs: object) -> object:
        try:
            return method(*args, **kwargs)
        except exceptions.LoxiLBResourceNotFoundException as exc:
            # Must come before LoxiLBDriverException (and before DriverError) due to MRO:
            # LoxiLBResourceNotFoundException -> LoxiLBDriverException -> driver_exceptions.DriverError
            # Use str(exc) for user_fault_string so the resource_id is visible to the end user.
            raise driver_exceptions.NotFound(
                user_fault_string=str(exc),
                operator_fault_string=str(exc),
            ) from exc
        except exceptions.LoxiLBResourceConflictException as exc:
            # octavia-lib exposes no Conflict type; a resource conflict is a
            # driver-side error at the provider boundary -> DriverError (the
            # 409 still surfaces in the fault strings). Live-confirmed 2026-06-01.
            raise driver_exceptions.DriverError(
                user_fault_string=str(exc),
                operator_fault_string=f"ResourceConflict: {exc}",
            ) from exc
        except exceptions.LoxiLBDriverException as exc:
            raise driver_exceptions.DriverError(
                user_fault_string=getattr(exc, "fault_string", None) or str(exc),
                operator_fault_string=f"{type(exc).__name__}: {exc}",
            ) from exc
        except pydantic.ValidationError as exc:
            # Malformed Octavia payload rejected by frozen+strict intent model.
            # Translate to DriverError (not UnsupportedOptionError) — this is a
            # data-integrity violation at the Octavia API boundary, not an unsupported
            # option. Using DriverError matches the disposition in 03-04a-PLAN.md.
            # MRO of pydantic.ValidationError: ValidationError -> ValueError -> Exception;
            # none of these are in the LoxiLBDriverException chain, so this clause is
            # required to prevent raw ValidationError from escaping the boundary (T-03-04a-01).
            raise driver_exceptions.DriverError(
                user_fault_string=str(exc),
                operator_fault_string=f"ValidationError: {exc}",
            ) from exc
        except (
            driver_exceptions.UnsupportedOptionError,
            driver_exceptions.NotFound,
            driver_exceptions.DriverError,
        ):
            # Pure octavia-lib types (not wrapping a LoxiLB exception) — pass through unchanged
            raise
    return cast(F, wrapper)


class OperationalMetrics:
    """Tracks operational metrics for the LoxiLB driver."""
    
    def __init__(self) -> None:
        self.start_time = time.time()
        self.operation_count = 0
        self.cascade_delete_count = 0
        self.state_inconsistency_count = 0
        self.endpoint_api_usage_count = 0
        self.service_recreation_count = 0
        self.error_count = 0

    def record_operation(self, operation_type: str, success: bool = True) -> None:
        """Record an operation."""
        self.operation_count += 1
        if not success:
            self.error_count += 1
        LOG.debug("Recorded %s operation (success=%s)", operation_type, success)

    def record_cascade_delete(self, affected_resources: int) -> None:
        """Record a cascade delete operation."""
        self.cascade_delete_count += 1
        LOG.warning("Cascade delete recorded affecting %d resources", affected_resources)

    def record_state_inconsistency(self, resource_type: str, resource_id: str) -> None:
        """Record a state inconsistency detection."""
        self.state_inconsistency_count += 1
        LOG.error("State inconsistency recorded for %s %s", resource_type, resource_id)

    def record_endpoint_api_usage(self) -> None:
        """Record successful endpoint API usage."""
        self.endpoint_api_usage_count += 1
        LOG.debug("Endpoint API usage recorded")

    def record_service_recreation(self) -> None:
        """Record service recreation fallback."""
        self.service_recreation_count += 1
        LOG.info("Service recreation recorded")

    def get_metrics(self) -> dict[str, Any]:
        """Get current metrics."""
        uptime = time.time() - self.start_time
        return {
            'uptime_seconds': uptime,
            'total_operations': self.operation_count,
            'cascade_deletes': self.cascade_delete_count,
            'state_inconsistencies': self.state_inconsistency_count,
            'endpoint_api_usage': self.endpoint_api_usage_count,
            'service_recreations': self.service_recreation_count,
            'errors': self.error_count,
            'success_rate': (
                (self.operation_count - self.error_count) / max(self.operation_count, 1)
            ),
            'cascade_delete_rate': (
                self.cascade_delete_count / max(self.operation_count, 1)
            ),
            'endpoint_api_efficiency': (
                self.endpoint_api_usage_count / max(
                    self.endpoint_api_usage_count + self.service_recreation_count, 1
                )
            )
        }


class LoxiLBProviderDriver(driver_lib.ProviderDriver):
    """Enhanced LoxiLB provider driver with architectural fixes and monitoring."""

    def __init__(self) -> None:
        """Initialize enhanced LoxiLB provider driver."""
        super().__init__()
        
        # Initialize status callback (will be set by Octavia when driver is loaded)
        # RPC is now used for all status updates
        
        # Initialize metrics tracking
        self.metrics = OperationalMetrics()

        # Register configuration
        config.register_opts(CONF)

        # Validate configuration — raises cfg.RequiredOptError or
        # cfg.ConfigFileValueError directly on invalid config (CR-07).
        # validate_config() returns None on success; the old pattern of
        # checking `if config_errors:` was dead code since the function
        # never returned a list.
        config.validate_config(CONF)

        # Setup logging
        config.setup_logging(CONF)

        # Initialize components
        self.config = CONF.loxilb
        self.api_client = LoxiLBAPIClient(self.config)
        # D-60 Stage C: ResourceMapper facade deleted; provider_driver uses None for
        # resource_mapper in the legacy sub-driver constructors.  The provider driver's
        # CRUD methods in Phase 3+ exclusively use RPC cast — no sub-driver method is
        # called on the provider-side hot path, so None is safe.  The legacy
        # get_loadbalancer_stats path returns an empty dict (no DB from API process).
        self.resource_mapper = None

        # Initialize RPC client (D-53/RUNTIME-03: use LOXILB_RPC_NAMESPACE, not
        # the private octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT)
        self.target = messaging.Target(
            namespace=loxilb_constants.LOXILB_RPC_NAMESPACE,
            topic=self.config.rpc_topic,
            version='1.0',
            fanout=False,
        )
        self.client = messaging.get_rpc_client(
            messaging.get_transport(CONF), self.target
        )

        LOG.info("LoxiLB RPC client initialized with namespace=%s, topic=%s",
                 loxilb_constants.LOXILB_RPC_NAMESPACE,
                 self.config.rpc_topic)

        # Initialize sub-drivers
        self.loadbalancer_driver = loadbalancer_driver.LoadBalancerDriver(
            self.api_client, self.resource_mapper, self.config
        )
        self.listener_driver = listener_driver.ListenerDriver(
            self.api_client, self.resource_mapper, self.config
        )
        self.pool_driver = pool_driver.PoolDriver(
            self.api_client, self.resource_mapper, self.config
        )
        self.member_driver = member_driver.MemberDriver(
            self.api_client, self.resource_mapper, self.config
        )
        self.healthmonitor_driver = healthmonitor_driver.HealthMonitorDriver(
            self.api_client, self.resource_mapper, self.config
        )
        
    def set_status_callback(self, status_callback: object) -> None:
        """No-op (CONTRACT-14): Octavia owns status-callback semantics; driver returns None."""
        return None

    # Provider Information Methods (CONTRACT-11 / RUNTIME-11)
    def get_supported_flavor_metadata(self) -> dict[str, Any]:
        """Return vip_mode flavor metadata key (D-01/VIP-01/VIP-02).

        The 'vip_mode' flavor key allows per-LB override of the global
        [loxilb] vip_mode setting.  Valid values are 'bgp' (LoxiLB advertises
        the VIP via BGP, VIP-01) or 'l2_aap' (driver plumbs VIP via Neutron
        allowed-address-pairs, VIP-02).

        All other flavor metadata keys are unsupported in v1 (RUNTIME-11).

        Octavia's provider contract (and the ``/lbaas/providers/<provider>/
        flavor_capabilities`` API) requires a flat ``{capability_name:
        description_string}`` mapping — the description value MUST be a plain
        string. Embedding a JSON-schema dict (type/enum) here makes octavia-api
        reject the response with HTTP 400 ("Value should be string"). The valid
        values are therefore documented inline in the description; per-value
        validation lives in ``validate_flavor``.

        The description is deliberately COMMA-FREE: octavia-tempest-plugin's
        ``[load_balancer] expected_flavor_capability`` (FlavorCapabilitiesAPITest,
        GATE-05) is an oslo ``DictOpt`` parsed as ``name:description`` pairs split
        on commas, so a comma in the description makes the gate's tempest.conf
        unparseable. Use semicolons/dashes instead of commas (live-confirmed
        2026-06-01).
        """
        return {
            "vip_mode": (
                "VIP networking mode for this load balancer. "
                "Overrides the global [loxilb] vip_mode setting. "
                "Valid values: 'bgp' (LoxiLB advertises VIP via BGP - VIP-01) "
                "or 'l2_aap' (driver plumbs VIP via Neutron AAP - VIP-02)."
            ),
            # HA-AS-01: per-LB load-balancer topology. The Octavia A/S contract
            # selects topology PER-LB via the flavor (NOT the cloud-wide
            # [loxilb] default_topology — Pitfall 4). Per the Phase-6 comma-free
            # lesson the VALUE is a plain string (no JSON-schema dict; embedding
            # one makes octavia-api return HTTP 400). The description is
            # deliberately COMMA-FREE: octavia-tempest's expected_flavor_capability
            # is an oslo DictOpt split on commas. ACTIVE_ACTIVE is deferred and
            # rejected by validate_flavor; valid values are SINGLE / ACTIVE_STANDBY.
            "loadbalancer_topology": (
                "Load balancer topology for this load balancer. "
                "Overrides the global [loxilb] default_topology setting. "
                "Valid values: 'SINGLE' (one driver-managed LoxiLB VM) "
                "or 'ACTIVE_STANDBY' (a driver-managed 2-VM HA pair - HA-AS-01)."
            ),
        }

    def get_supported_availability_zone_metadata(self) -> dict[str, Any]:
        """Return the AZ-metadata contract (D-09).

        Mirrors the amphora driver's availability_zone_schema.py intent: the
        keys an operator may set in an availability-zone profile for this
        provider.  Multi-AZ scheduling is OPT-IN — these keys are never required
        (an LB created without an AZ profile is unaffected, D-09).

        Octavia's provider contract requires a flat ``{name: description_string}``
        mapping; each VALUE is a plain COMMA-FREE string (same Phase-6 lesson as
        get_supported_flavor_metadata — a nested dict makes octavia-api return
        HTTP 400; a comma breaks the gate's DictOpt parsing). Per-value
        validation lives in ``validate_availability_zone``.
        """
        return {
            "compute_zone": (
                "The Nova compute availability zone in which to boot this "
                "load balancer's driver-managed LoxiLB VM(s)."
            ),
            "management_network": (
                "The Neutron network ID used for LoxiLB VM management traffic "
                "(overrides the global [loxilb] management network)."
            ),
            "valid_vip_networks": (
                "Space-separated Neutron network IDs allowed for VIP use "
                "(overrides the cloud-wide allowed-VIP-network list)."
            ),
        }

    # Load Balancer Management Methods
    @_translate_loxilb_exceptions
    def loadbalancer_create(self, loadbalancer: object) -> None:
        """Create a load balancer — validate intent and dispatch via RPC (D-57, D-62).

        Threads the EXPANDED flavor + availability_zone metadata to the worker on
        the cast (mirrors the amphora benchmark v2/driver.py:150-158). The
        per-LB ``loadbalancer_topology`` (HA-AS-01) lives in ``flavor`` — the
        worker reads it to select SINGLE vs ACTIVE_STANDBY per-LB (Pitfall 4),
        not the cloud-wide ``CONF.loxilb.default_topology``. octavia-lib leaves
        unprovided metadata as the ``Unset`` sentinel; normalize both to None
        so the cast payload is JSON-clean (amphora does the same).
        """
        intent = LoadBalancer.from_octavia(loadbalancer)
        # D-02 (08-03): thread the active LoxiLB version adapter so the
        # in-progress-gap cases (4/5) are capability-gated, fail-closed.
        validate_loxilb_compatible(
            intent, getattr(self.api_client, "version_adapter", None)
        )
        flavor = utils.unset_to_none(getattr(loadbalancer, "flavor", None))
        availability_zone = utils.unset_to_none(
            getattr(loadbalancer, "availability_zone", None)
        )
        LOG.info("loxilb:Creating load balancer %s via RPC cast", intent.id)
        try:
            self.client.cast(
                {},
                "create_load_balancer",
                intent_dict=intent.model_dump(),
                flavor=flavor,
                availability_zone=availability_zone,
            )
            # CR-03: do NOT push ACTIVE here — the cast is fire-and-forget.
            # The controller worker's LoxiLBStatusListener pushes ACTIVE (or ERROR)
            # asynchronously after the TaskFlow completes.
            self.metrics.record_operation("loadbalancer_create", success=True)
        except Exception as exc:
            # Synchronous failure (cast setup failed) — push ERROR immediately.
            status_pusher.push_lb_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("loadbalancer_create", success=False)
            raise

    @_translate_loxilb_exceptions
    def loadbalancer_failover(self, loadbalancer_id: str) -> None:
        """Failover a load balancer via strategy delegation (CONTRACT-07).

        Casts ``loadbalancer_failover`` to the controller worker.  The worker
        delegates to the active ``BackendStrategy.failover(lb_id)``:

        - ``ExternalClusterStrategy.failover`` is a no-op (EXT-03 Phase 4).
        - ``BackendStrategy`` base raises ``DriverError`` for strategies that
          do not override ``failover()``.

        The cast is fire-and-forget (one-way RPC); any DriverError surfaced by
        the strategy is reported asynchronously via the status listener channel,
        not synchronously from this call site (CONTRACT-07).

        Args:
            loadbalancer_id: Octavia UUID of the load balancer to fail over.
        """
        LOG.info("loxilb:Failing over load balancer %s via RPC cast", loadbalancer_id)
        self.client.cast({}, "loadbalancer_failover", loadbalancer_id=loadbalancer_id)
        self.metrics.record_operation("loadbalancer_failover", success=True)

    @_translate_loxilb_exceptions
    def loadbalancer_delete(self, loadbalancer: object, cascade: bool = False) -> None:
        """Delete a load balancer — dispatch via RPC (D-57, D-62).

        Bug #44 (GAP-LX-006): the DELETE/cascade path must NOT run the
        create/update option-support gate (``validate_loxilb_compatible``).
        tempest always creates listeners with ``connection_limit=200``; running
        the gate here made ``loadbalancer delete --cascade`` raise
        ``UnsupportedOptionError`` (case-9b) -> octavia-api returned HTTP 501 ->
        the LB was never torn down -> the resource wedged PENDING -> retried
        deletes returned 409 Conflict, failing ``tearDownClass`` across 12 API +
        scenario classes. Deletion must tear down whatever exists regardless of
        the resources' stored options; option-support validation is a
        CREATE/UPDATE admission concern only (gate still runs in
        ``loadbalancer_create`` / ``loadbalancer_update`` — GAP-LX-026 unchanged).
        """
        intent = LoadBalancer.from_octavia(loadbalancer)
        LOG.info("loxilb:Deleting load balancer %s cascade=%s via RPC cast", intent.id, cascade)
        try:
            self.client.cast(
                {}, "delete_load_balancer", intent_dict=intent.model_dump(), cascade=cascade
            )
            # CR-03: terminal DELETED status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("loadbalancer_delete", success=True)
        except Exception as exc:
            status_pusher.push_lb_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("loadbalancer_delete", success=False)
            raise

    @_translate_loxilb_exceptions
    def loadbalancer_update(
        self, old_loadbalancer: dict, new_loadbalancer: dict
    ) -> None:
        """Update a load balancer — validate intent and dispatch via RPC (D-62)."""
        old_intent = LoadBalancer.from_octavia(old_loadbalancer)
        new_intent = LoadBalancer.from_octavia_update(
            old_loadbalancer, new_loadbalancer)  # bug #32
        # D-02 (08-03): thread the active LoxiLB version adapter (fail-closed).
        validate_loxilb_compatible(
            new_intent, getattr(self.api_client, "version_adapter", None)
        )
        LOG.info("loxilb:Updating load balancer %s via RPC cast", new_intent.id)
        try:
            self.client.cast(
                {},
                "update_load_balancer",
                intent_dict=new_intent.model_dump(),
                old_intent_dict=old_intent.model_dump(),
            )
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("loadbalancer_update", success=True)
        except Exception as exc:
            status_pusher.push_lb_status(
                new_intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("loadbalancer_update", success=False)
            raise

    # Listener Management Methods
    @_translate_loxilb_exceptions
    def listener_create(self, listener: object) -> None:
        """Create a listener — validate intent and dispatch via RPC (D-62)."""
        intent = Listener.from_octavia(listener)
        LOG.info("loxilb:Creating listener %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "create_listener", intent_dict=intent.model_dump())
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("listener_create", success=True)
        except Exception as exc:
            status_pusher.push_listener_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("listener_create", success=False)
            raise

    @_translate_loxilb_exceptions
    def listener_delete(self, listener: object) -> None:
        """Delete a listener — validate intent and dispatch via RPC (D-62)."""
        intent = Listener.from_octavia(listener)
        LOG.info("loxilb:Deleting listener %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "delete_listener", intent_dict=intent.model_dump())
            # CR-03: terminal DELETED status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("listener_delete", success=True)
        except Exception as exc:
            status_pusher.push_listener_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("listener_delete", success=False)
            raise

    @_translate_loxilb_exceptions
    def listener_update(self, old_listener: object, new_listener: object) -> None:
        """Update a listener — validate intent and dispatch via RPC (D-62)."""
        old_intent = Listener.from_octavia(old_listener)
        new_intent = Listener.from_octavia_update(
            old_listener, new_listener)  # bug #32
        LOG.info("loxilb:Updating listener %s via RPC cast", new_intent.id)
        try:
            self.client.cast(
                {},
                "update_listener",
                intent_dict=new_intent.model_dump(),
                old_intent_dict=old_intent.model_dump(),
            )
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("listener_update", success=True)
        except Exception as exc:
            status_pusher.push_listener_status(
                new_intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("listener_update", success=False)
            raise

    # Pool Management Methods
    @_translate_loxilb_exceptions
    def pool_create(self, pool: object) -> None:
        """Create a pool — validate intent and dispatch via RPC (D-62)."""
        intent = Pool.from_octavia(pool)
        LOG.info("loxilb:Creating pool %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "create_pool", intent_dict=intent.model_dump())
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("pool_create", success=True)
        except Exception as exc:
            status_pusher.push_pool_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("pool_create", success=False)
            raise

    @_translate_loxilb_exceptions
    def pool_delete(self, pool: object) -> None:
        """Delete a pool — validate intent and dispatch via RPC (D-62)."""
        intent = Pool.from_octavia(pool)
        LOG.info("loxilb:Deleting pool %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "delete_pool", intent_dict=intent.model_dump())
            # CR-03: terminal DELETED status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("pool_delete", success=True)
        except Exception as exc:
            status_pusher.push_pool_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("pool_delete", success=False)
            raise

    @_translate_loxilb_exceptions
    def pool_update(self, old_pool: object, new_pool: object) -> None:
        """Update a pool — validate intent and dispatch via RPC (D-62)."""
        old_intent = Pool.from_octavia(old_pool)
        new_intent = Pool.from_octavia_update(old_pool, new_pool)  # bug #32
        LOG.info("loxilb:Updating pool %s via RPC cast", new_intent.id)
        try:
            self.client.cast(
                {},
                "update_pool",
                intent_dict=new_intent.model_dump(),
                old_intent_dict=old_intent.model_dump(),
            )
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("pool_update", success=True)
        except Exception as exc:
            status_pusher.push_pool_status(
                new_intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("pool_update", success=False)
            raise

    # Member Management Methods
    @_translate_loxilb_exceptions
    def member_create(self, member: object) -> None:
        """Create a member — validate intent and dispatch via RPC (D-62)."""
        intent = Member.from_octavia(member)
        LOG.info("loxilb:Creating member %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "create_member", intent_dict=intent.model_dump())
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("member_create", success=True)
        except Exception as exc:
            status_pusher.push_member_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("member_create", success=False)
            raise

    @_translate_loxilb_exceptions
    def member_delete(self, member: object) -> None:
        """Delete a member — validate intent and dispatch via RPC (D-62)."""
        intent = Member.from_octavia(member)
        LOG.info("loxilb:Deleting member %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "delete_member", intent_dict=intent.model_dump())
            # CR-03: terminal DELETED status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("member_delete", success=True)
        except Exception as exc:
            status_pusher.push_member_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("member_delete", success=False)
            raise

    @_translate_loxilb_exceptions
    def member_update(self, old_member: object, new_member: object) -> None:
        """Update a member — validate intent and dispatch via RPC (D-62)."""
        old_intent = Member.from_octavia(old_member)
        new_intent = Member.from_octavia_update(old_member, new_member)  # bug #32
        LOG.info("loxilb:Updating member %s via RPC cast", new_intent.id)
        try:
            self.client.cast(
                {},
                "update_member",
                intent_dict=new_intent.model_dump(),
                old_intent_dict=old_intent.model_dump(),
            )
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("member_update", success=True)
        except Exception as exc:
            status_pusher.push_member_status(
                new_intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("member_update", success=False)
            raise

    @_translate_loxilb_exceptions
    def member_batch_update(self, pool_id: str, members: list[object] | None) -> None:
        """Batch update members for a pool via RPC (CONTRACT-06 signature).

        Dispatches the full desired-state member list for the pool to the
        controller worker, which reconciles against the current LoxiLB state.

        Args:
            pool_id: UUID of the pool whose members are being updated
            members: List of member dicts (Octavia API shape) representing
                     the FULL desired member list for the pool

        Raises:
            DriverError: If the RPC cast fails
        """
        LOG.info(
            "loxilb:Batch updating members for pool %s (%d members) via RPC cast",
            pool_id,
            len(members) if members else 0,
        )
        self.client.cast(
            {},
            "member_batch_update",
            pool_id=pool_id,
            members=[
                Member.from_octavia(m).model_dump()
                for m in (members or [])
            ],
        )
        self.metrics.record_operation("member_batch_update", success=True)

    # Health Monitor Management Methods
    @_translate_loxilb_exceptions
    def health_monitor_create(self, healthmonitor: object) -> None:
        """Create a health monitor — validate intent and dispatch via RPC (D-62)."""
        intent = HealthMonitor.from_octavia(healthmonitor)
        LOG.info("loxilb:Creating health monitor %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "create_health_monitor", intent_dict=intent.model_dump())
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("health_monitor_create", success=True)
        except Exception as exc:
            status_pusher.push_hm_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("health_monitor_create", success=False)
            raise

    @_translate_loxilb_exceptions
    def health_monitor_delete(self, healthmonitor: object) -> None:
        """Delete a health monitor — validate intent and dispatch via RPC (D-62)."""
        intent = HealthMonitor.from_octavia(healthmonitor)
        LOG.info("loxilb:Deleting health monitor %s via RPC cast", intent.id)
        try:
            self.client.cast({}, "delete_health_monitor", intent_dict=intent.model_dump())
            # CR-03: terminal DELETED status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("health_monitor_delete", success=True)
        except Exception as exc:
            status_pusher.push_hm_status(
                intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("health_monitor_delete", success=False)
            raise

    @_translate_loxilb_exceptions
    def health_monitor_update(
        self, old_healthmonitor: object, new_healthmonitor: object
    ) -> None:
        """Update a health monitor — validate intent and dispatch via RPC (D-62)."""
        old_intent = HealthMonitor.from_octavia(old_healthmonitor)
        new_intent = HealthMonitor.from_octavia_update(
            old_healthmonitor, new_healthmonitor)  # bug #32
        LOG.info("loxilb:Updating health monitor %s via RPC cast", new_intent.id)
        try:
            self.client.cast(
                {},
                "update_health_monitor",
                intent_dict=new_intent.model_dump(),
                old_intent_dict=old_intent.model_dump(),
            )
            # CR-03: terminal ACTIVE status pushed by worker's LoxiLBStatusListener.
            self.metrics.record_operation("health_monitor_update", success=True)
        except Exception as exc:
            status_pusher.push_hm_status(
                new_intent.id, "ERROR", fault_string=str(exc)
            )
            self.metrics.record_operation("health_monitor_update", success=False)
            raise

    # Statistics and Monitoring Methods (CONTRACT-11 / RUNTIME-11)
    @_translate_loxilb_exceptions
    def validate_flavor(self, flavor_metadata: dict[str, Any]) -> None:
        """Validate flavor metadata (D-01/D-03).

        Only the 'vip_mode' key is supported.  Empty or None flavor is valid
        (the global [loxilb] vip_mode default applies).

        Args:
            flavor_metadata: Flavor metadata dict to validate.

        Raises:
            UnsupportedOptionError: If any key other than 'vip_mode' is present,
                if 'vip_mode' has an invalid value, or if the per-LB vip_mode
                conflicts with the operator-configured external cluster mode (D-03).
        """
        # Empty or None flavor — valid, global default applies.
        if not flavor_metadata:
            return

        # Reject unsupported keys. 'vip_mode' (D-01/RUNTIME-11) and
        # 'loadbalancer_topology' (HA-AS-01) are the supported flavor keys.
        unsupported = set(flavor_metadata.keys()) - {
            "vip_mode",
            "loadbalancer_topology",
        }
        if unsupported:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    f"Unsupported flavor key(s): {sorted(unsupported)}. "
                    "Supported flavor keys: 'vip_mode' and 'loadbalancer_topology'."
                ),
                operator_fault_string=(
                    "LoxiLB provider accepts only 'vip_mode' (D-01/RUNTIME-11) and "
                    "'loadbalancer_topology' (HA-AS-01). "
                    f"Received extra keys: {sorted(unsupported)}"
                ),
            )

        # Validate 'loadbalancer_topology' value (HA-AS-01 / T-09-03). Only
        # SINGLE and ACTIVE_STANDBY are accepted in v1; ACTIVE_ACTIVE is
        # explicitly deferred and rejected (D-deferred).
        topology = flavor_metadata.get("loadbalancer_topology")
        if topology is not None and topology not in ("SINGLE", "ACTIVE_STANDBY"):
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    f"Invalid loadbalancer_topology '{topology}'. "
                    "Valid values: 'SINGLE' or 'ACTIVE_STANDBY'."
                ),
                operator_fault_string=(
                    "HA-AS-01: loadbalancer_topology must be 'SINGLE' or "
                    f"'ACTIVE_STANDBY' (ACTIVE_ACTIVE deferred), got '{topology}'."
                ),
            )

        # Validate 'vip_mode' value.
        vip_mode = flavor_metadata.get("vip_mode")
        if vip_mode is not None and vip_mode not in ("bgp", "l2_aap"):
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    f"Invalid vip_mode '{vip_mode}'. "
                    "Valid values: 'bgp', 'l2_aap'."
                ),
                operator_fault_string=(
                    f"D-01: vip_mode must be 'bgp' or 'l2_aap', got '{vip_mode}'."
                ),
            )

        # D-03 external-mode conflict check: if the operator has configured a specific
        # vip_mode for the external cluster, a per-LB override that contradicts it is
        # rejected so the operator's cluster configuration is not silently bypassed.
        if vip_mode is not None:
            try:
                deployment_topology = CONF.loxilb.deployment_topology
                cluster_vip_mode = CONF.loxilb.vip_mode
            except Exception:
                # Config not registered (e.g. unit-test context) — skip D-03 check.
                deployment_topology = None
                cluster_vip_mode = None
            if (
                deployment_topology == "external"
                and cluster_vip_mode is not None
                and vip_mode != cluster_vip_mode
            ):
                raise driver_exceptions.UnsupportedOptionError(
                    user_fault_string=(
                        f"vip_mode '{vip_mode}' conflicts with operator-configured "
                        f"cluster mode '{cluster_vip_mode}' (D-03). "
                        "Change the global [loxilb] vip_mode to match or remove "
                        "the per-LB flavor override."
                    ),
                    operator_fault_string=(
                        f"D-03 conflict: per-LB vip_mode='{vip_mode}' vs "
                        f"CONF.loxilb.vip_mode='{cluster_vip_mode}' "
                        "in external topology."
                    ),
                )

    @_translate_loxilb_exceptions
    def validate_availability_zone(
        self, availability_zone_metadata: dict[str, Any]
    ) -> None:
        """Validate availability-zone metadata (D-09).

        Multi-AZ scheduling is OPT-IN — an empty or None metadata is always
        valid (no AZ profile, the global defaults apply). Only the keys
        advertised by ``get_supported_availability_zone_metadata`` are accepted;
        any other key is rejected. Values are descriptions/IDs only and are not
        executed (T-09-04).

        Args:
            availability_zone_metadata: AZ metadata dict to validate.

        Raises:
            UnsupportedOptionError: If any unsupported key is present.
        """
        # Empty or None AZ metadata — valid, opt-in (D-09).
        if not availability_zone_metadata:
            return

        supported = {"compute_zone", "management_network", "valid_vip_networks"}
        unsupported = set(availability_zone_metadata.keys()) - supported
        if unsupported:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    f"Unsupported availability zone key(s): {sorted(unsupported)}. "
                    f"Supported keys: {sorted(supported)}."
                ),
                operator_fault_string=(
                    "LoxiLB provider AZ metadata accepts only "
                    f"{sorted(supported)} (D-09). "
                    f"Received extra keys: {sorted(unsupported)}"
                ),
            )

    # Statistics Methods
    def get_loadbalancer_stats(self, loadbalancer_id: str) -> dict[str, Any]:
        """Get load balancer statistics.

        Args:
            loadbalancer_id: Load balancer ID

        Returns:
            Dictionary containing load balancer statistics

        Raises:
            DriverError: If retrieving statistics fails
        """
        # D-60 Stage C: LoadBalancerDriver.get_stats is not implemented in Phase 3.
        # Return empty stats dict as a no-op placeholder.  Phase 4 RUNTIME-09 will
        # wire a real LoxiLB-side probe via the strategy layer.
        LOG.debug(
            "loxilb: get_loadbalancer_stats lb=%s (Phase 3 stub — returns empty dict)",
            loadbalancer_id,
        )
        return {
            "loadbalancers": [
                {
                    "id": loadbalancer_id,
                    "stats": {
                        "bytes_in": 0,
                        "bytes_out": 0,
                        "total_connections": 0,
                        "active_connections": 0,
                        "request_errors": 0,
                    },
                }
            ]
        }

    # Driver Management Methods (CONTRACT-11 / RUNTIME-11)
    # NOTE: validate_availability_zone is defined above (near validate_flavor)
    # and now implements the D-09 AZ-metadata contract (compute_zone /
    # management_network / valid_vip_networks; opt-in, never required). The old
    # RUNTIME-11 "raise on any non-empty input" stub was removed here when the
    # AZ contract shipped in 09-02 (HA-AS-01).

    def get_resource_versions(self) -> dict[str, str]:
        """Get supported resource versions.

        Returns:
            Dictionary mapping resource types to supported versions
        """
        return {
            "loadbalancer": "1.0",
            "listener": "1.0",
            "pool": "1.0",
            "member": "1.0",
            "healthmonitor": "1.0",
            "l7policy": "1.0",
            "l7rule": "1.0",
        }

    def health_check(self) -> bool:
        """Perform driver health check.

        Returns:
            True if driver is healthy, False otherwise
        """
        try:
            return self.api_client.health_check()
        except Exception as e:
            LOG.error(f"Driver health check failed: {e}")
            return False

    def get_driver_status(self) -> dict[str, Any]:
        """Get driver status information.

        Returns:
            Dictionary containing driver status information
        """
        try:
            # LoxiLBAPIClient exposes get_status() (not get_cluster_status) and has
            # no get_capabilities(); driver capabilities come from the provider
            # driver's own supported-flavor metadata.
            cluster_status = self.api_client.get_status()
            driver_stats = utils.get_driver_stats()

            return {
                "driver_name": constants.DRIVER_NAME,
                "driver_version": constants.DRIVER_VERSION,
                "provider_name": constants.PROVIDER_NAME,
                "healthy": self.health_check(),
                "cluster_status": cluster_status,
                "statistics": driver_stats,
                "endpoints": self.config.api_endpoints,
                "capabilities": self.get_supported_flavor_metadata(),
                "operational_metrics": self.metrics.get_metrics(),
            }
        except Exception as e:
            LOG.error(f"Failed to get driver status: {e}")
            return {
                "driver_name": constants.DRIVER_NAME,
                "driver_version": constants.DRIVER_VERSION,
                "healthy": False,
                "error": str(e),
            }

    # Cleanup Methods
    def cleanup(self) -> None:
        """Cleanup driver resources."""
        try:
            if hasattr(self, "api_client"):
                self.api_client.close()
            LOG.info("LoxiLB provider driver cleanup completed")
        except Exception as e:
            LOG.error(f"Error during driver cleanup: {e}")

    def __del__(self) -> None:
        """Destructor to ensure cleanup."""
        try:
            self.cleanup()
        except Exception as e:
            LOG.error("Cleanup during destruction failed: %s", str(e))
    
    # L7 Policy Management Methods (CONTRACT-02 — synchronous UnsupportedOptionError)
    # LoxiLB v1 does not support L7 policy/rule semantics (GAP-LX-019).
    # These methods raise BEFORE any RPC cast — Pitfall 1 from 03-RESEARCH.md.
    # Worker-side L7 endpoints were removed in Plan 03-04b (B-4 done criterion).

    def l7policy_create(self, l7policy: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )

    def l7policy_delete(self, l7policy: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )

    def l7policy_update(self, old_l7policy: object, new_l7policy: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )

    # L7 Rule Management Methods (CONTRACT-02 — synchronous UnsupportedOptionError)

    def l7rule_create(self, l7rule: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )

    def l7rule_delete(self, l7rule: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )

    def l7rule_update(self, old_l7rule: object, new_l7rule: object) -> None:
        """Raise UnsupportedOptionError — L7 not supported in LoxiLB v1 (CONTRACT-02)."""
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                "L7 policies/rules are not supported by the LoxiLB provider in v1. "
                "Tracked in GAP-LX-019. See docs/loxilb-gap-register.md."
            ),
            operator_fault_string=(
                "L7 policy/rule semantics are not implementable on LoxiLB until "
                "GAP-LX-019 lands. v1 raises UnsupportedOptionError synchronously per CONTRACT-02."
            ),
        )
