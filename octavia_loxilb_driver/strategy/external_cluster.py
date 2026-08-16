"""ExternalClusterStrategy — fully operational Phase-4 external backend (D-56)."""

from typing import Any

import octavia_lib.api.drivers.exceptions as driver_exceptions
from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging

from octavia_loxilb_driver.common import state_reconciler as sr_module
from octavia_loxilb_driver.common import status_pusher
from octavia_loxilb_driver.common.utils import (
    _make_service_name,
    map_octavia_protocol_to_loxilb,
)
from octavia_loxilb_driver.driver import (
    healthmonitor_driver,
    listener_driver,
    loadbalancer_driver,
    member_driver,
    pool_driver,
)
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.strategy.base import BackendStrategy, SubDrivers

LOG = logging.getLogger(__name__)


def _check_vip_collision(
    store: Any,
    vip: str,
    port: int,
    proto: str,
    project_id: str,
    session: Any = None,
) -> None:
    """Check for cross-tenant VIP:port:proto collision (EXT-04/D-06).

    Raises UnsupportedOptionError if the (vip, port, proto) tuple is already
    claimed by a different project_id on this external LoxiLB cluster.

    The caller is responsible for holding the with_lb_locked context before
    invoking this function to prevent a read-before-write race (RESEARCH
    Pitfall 4).

    WR-01 fix: accepts an optional ``session`` parameter which is the live
    session yielded by ``with_lb_locked``. Passing it causes the collision
    SELECT to run inside the FOR UPDATE lock window, preventing a concurrent
    first-time inserter from committing a row between the lock acquisition
    and this read (InnoDB REPEATABLE READ snapshot gap).

    Args:
        store: ResourceMappingStore instance (self.resource_mapper).
        vip: VIP address string, e.g. '10.0.0.1'.
        port: Integer listener port (listener.protocol_port), e.g. 80.
              NOTE: this must be the integer port number from the Listener
              schema, NOT intent.vip_port_id which is a Neutron port UUID.
        proto: LoxiLB-collapsed lowercase protocol string, e.g. 'tcp', 'udp'.
        project_id: The caller's Octavia project UUID.
        session: Optional live Session from with_lb_locked (WR-01 fix).

    Raises:
        driver_exceptions.UnsupportedOptionError: if a different project
            already owns the same VIP:port:proto tuple.
    """
    # WR-01 fix: pass the locked session so the SELECT runs inside the lock
    # transaction, not in a new snapshot session (session B).
    existing = store.query_by_vip_port_proto(vip, port, proto, session=session)
    if existing and existing.project_id != project_id:
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                f"VIP {vip}:{port}/{proto} is already owned by a different "
                "project on this external LoxiLB cluster. "
                "Native per-tenant isolation (FR-20) is planned for v1.x."
                
            ),
            operator_fault_string=(
                f"EXT-04 collision: {vip}:{port}/{proto} owned by project {existing.project_id}, caller is {project_id}."
                
            ),
        )


class ExternalClusterStrategy(BackendStrategy):
    """Strategy for an operator-managed external LoxiLB cluster (D-56).

    The LoxiLB cluster pre-exists; ``teardown`` is a no-op.

    Phase 4 (this plan — 04-03):
    - ``failover`` pushes ``ACTIVE``/``ONLINE`` via ``status_pusher`` (EXT-03/
      RUNTIME-10).
    - ``heartbeat`` performs a real liveness probe via ``api_client.health_check()``
      (RUNTIME-09) and calls ``StateReconciler.validate_resource_consistency``
      for drift detection (EXT-02). Returns operating_status only (D-11).
    - ``bootstrap`` guards against cross-tenant VIP:port:proto collisions per
      listener before any sub-driver create call (EXT-04/D-06).

    Methods:
        get_sub_drivers(): Return the five standard sub-driver instances.
        bootstrap(intent): EXT-04 per-listener collision check under lock.
        teardown(intent, cascade): No-op.
        failover(lb_id): Push ACTIVE + ONLINE status (EXT-03).
        heartbeat(intent): Probe health_check + reconciler; return operating_status.
    """

    def __init__(self, api_client, resource_mapper, config):
        """Instantiate the five sub-drivers and the StateReconciler.

        Args:
            api_client: A ``LoxiLBAPIClient`` instance.
            resource_mapper: A ``ResourceMappingStore`` instance (confirmed:
                cmd/loxilb_controller_worker.py:115 passes store).
            config: The ``CONF.loxilb`` oslo.config group proxy.
        """
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config

        # EXT-02: StateReconciler for drift detection in heartbeat.
        self._reconciler = sr_module.StateReconciler(
            resource_mapper=resource_mapper, api_client=api_client
        )

        self.loadbalancer_driver = loadbalancer_driver.LoadBalancerDriver(
            api_client, resource_mapper, config
        )
        self.listener_driver = listener_driver.ListenerDriver(
            api_client, resource_mapper, config
        )
        self.pool_driver = pool_driver.PoolDriver(
            api_client, resource_mapper, config
        )
        self.member_driver = member_driver.MemberDriver(
            api_client, resource_mapper, config
        )
        self.healthmonitor_driver = healthmonitor_driver.HealthMonitorDriver(
            api_client, resource_mapper, config
        )

    def get_sub_drivers(self) -> SubDrivers:
        """Return the five sub-driver instances for this strategy."""
        return SubDrivers(
            lb=self.loadbalancer_driver,
            listener=self.listener_driver,
            pool=self.pool_driver,
            member=self.member_driver,
            healthmonitor=self.healthmonitor_driver,
        )

    def bootstrap(self, intent: LoadBalancer) -> None:
        """EXT-04/D-06: per-listener VIP:port:proto collision check before bootstrap.

        Iterates intent.listeners and calls _check_vip_collision once per
        listener using listener.protocol_port (int) and listener.protocol
        (str) inside a with_lb_locked context.

        CRITICAL (B1 fix): intent.vip_port_id is a Neutron port UUID string —
        it is NOT the integer listener port number. The integer port lives on
        each listener as listener.protocol_port. Never pass intent.vip_port_id
        as the port argument to query_by_vip_port_proto.

        If intent.listeners is empty at bootstrap time, the check is skipped
        (no listener = no LB rule to collide with yet).

        Raises:
            driver_exceptions.UnsupportedOptionError: if any listener's
                VIP:port:proto is already owned by a different project.
        """
        # EXT-04/D-06: Per-listener VIP:port:proto collision check before
        # allowing bootstrap. resource_mapper IS ResourceMappingStore
        # (confirmed: cmd/loxilb_controller_worker.py:115).
        # Uses listener.protocol_port (int) and listener.protocol (str) —
        # NOT intent.vip_port_id which is a Neutron port UUID string.
        vip = str(intent.vip_address)
        project_id = intent.project_id
        for listener in intent.listeners:
            port = listener.protocol_port  # int: e.g. 80, 443
            # CR-03 fix: translate Octavia protocol ("TCP", "HTTP", etc.) to
            # the LoxiLB-collapsed lowercase form ("tcp", "udp") before the
            # query.  loxilb_collapsed_protocol is always lowercase per
            # PROTOCOL_MAP in constants.py; comparing "TCP" (uppercase) to
            # stored "tcp" caused SQL WHERE to match nothing, making EXT-04
            # a no-op for all real-world protocols.  HTTP and HTTPS both
            # collapse to "tcp", which is the correct LoxiLB representation.
            proto = map_octavia_protocol_to_loxilb(listener.protocol)
            service_name = _make_service_name(project_id, intent.id)
            with self.resource_mapper.with_lb_locked(service_name) as session:
                # WR-01 fix: pass the locked session so the collision SELECT
                # executes inside the FOR UPDATE lock window (not in a fresh
                # snapshot session that would miss concurrent inserts).
                _check_vip_collision(
                    self.resource_mapper, vip, port, proto, project_id,
                    session=session,
                )
        LOG.debug(
            "loxilb:external-cluster bootstrap EXT-04 check passed for lb=%s",
            intent.id,
        )

    def teardown(self, intent: LoadBalancer, cascade: bool) -> None:
        """No-op: external cluster lifecycle is operator-managed."""
        LOG.debug(
            "loxilb:external-cluster teardown no-op for lb=%s cascade=%s",
            intent.id,
            cascade,
        )
        return None

    def failover(self, lb_id: str) -> None:
        """Push ACTIVE + ONLINE status to Octavia (EXT-03 / RUNTIME-10).

        The external LoxiLB cluster is operator-managed; the driver does not
        need to interact with LoxiLB itself. It only signals Octavia that the
        LB has recovered by pushing provisioning_status=ACTIVE and
        operating_status=ONLINE via the DriverLibrary status pusher.

        Args:
            lb_id: Octavia load-balancer UUID.
        """
        LOG.info(
            "loxilb:external-cluster failover lb=%s: pushing ACTIVE (EXT-03)",
            lb_id,
        )
        status_pusher.push_lb_status(
            lb_id,
            provisioning_status=lib_consts.ACTIVE,
            operating_status=lib_consts.ONLINE,
        )

    def heartbeat(self, intent: LoadBalancer) -> str:
        """Probe LoxiLB liveness and surface drift; return operating_status.

        NOTE: AMPH-03 references /netlox/v1/status/health but this endpoint does
        NOT exist in 3rdparty/loxilb/api/swagger.yml (A2). Using health_check()
        → GET /netlox/v1/version as the liveness signal. Flag for LoxiLB team
        review to add a dedicated /status/health endpoint.

        EXT-02 / D-12: surface drift via StateReconciler.validate_resource_consistency;
        the reconciler is surface-only — no auto-mutation occurs.

        D-11: heartbeat returns only the operating_status string; it does NOT
        call push_lb_status with a non-None provisioning_status. The
        HeartbeatService caller is responsible for the actual status push.

        RUNTIME-09: probe health via api_client.health_check().
        RUNTIME-10: caller (HeartbeatService) pushes the returned status.

        Args:
            intent: The LoadBalancer intent for this heartbeat cycle.

        Returns:
            str: lib_consts.ONLINE if the cluster is alive, lib_consts.OFFLINE
                 otherwise (including on any exception from health_check()).
        """
        try:
            alive = self.api_client.health_check()
            operating_status = str(
                lib_consts.ONLINE if alive else lib_consts.OFFLINE
            )
        except Exception:
            LOG.warning(
                "loxilb:external-cluster heartbeat probe failed lb=%s", intent.id
            )
            operating_status = str(lib_consts.OFFLINE)

        # EXT-02 / D-12: surface drift via status callbacks, no auto-mutation.
        try:
            self._reconciler.validate_resource_consistency(intent.id)
        except Exception:
            LOG.warning(
                "loxilb:external-cluster reconciler error lb=%s", intent.id
            )

        return operating_status
