"""BackendStrategy ABC + SubDrivers NamedTuple (ARCH-01)."""

from abc import ABC, abstractmethod
from typing import Any, NamedTuple

import octavia_lib.api.drivers.exceptions as driver_exceptions
from oslo_log import log as logging

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer

LOG = logging.getLogger(__name__)


class SubDrivers(NamedTuple):
    """Container for the five Octavia sub-driver instances (D-54)."""

    lb: Any
    listener: Any
    pool: Any
    member: Any
    healthmonitor: Any


class BackendStrategy(ABC):
    """Abstract base for LoxiLB deployment-topology strategies (ARCH-01).

    Concrete implementations decide how LoxiLB instances are discovered,
    bootstrapped, and torn down:

    - ``ExternalClusterStrategy`` — talks to an operator-managed LoxiLB
      cluster; ``bootstrap`` / ``teardown`` are no-ops (Phase 3 default).
    - ``AmphoraStyleStrategy`` — manages LoxiLB VM lifecycle (Phase 4).

    CONTRACT-07: ``failover`` has a concrete default that raises
    ``DriverError`` so a strategy that forgets to override it still returns
    a well-formed error to Octavia.
    """

    @abstractmethod
    def get_sub_drivers(self) -> SubDrivers:
        """Return the five resource sub-driver instances for this strategy."""

    @abstractmethod
    def bootstrap(self, intent: LoadBalancer) -> None:
        """Provision a LoxiLB backend for *intent* (e.g. boot a VM).

        Must return ``None`` on success.  Should be idempotent.
        """

    @abstractmethod
    def teardown(self, intent: LoadBalancer, cascade: bool) -> None:
        """Tear down the LoxiLB backend associated with *intent*.

        *cascade* mirrors the Octavia ``cascade`` delete flag.
        Must return ``None`` on success.
        """

    @abstractmethod
    def heartbeat(self, intent: LoadBalancer) -> Any:
        """Probe the LoxiLB backend for *intent* and return an operating status.

        Phase 4 RUNTIME-09 wires the real probe; concretions may return a
        placeholder until then.
        """

    def member_health(self, intent: LoadBalancer) -> dict:
        """Return per-member LoxiLB endpoint health for *intent* (#42).

        Returns a mapping ``{endpoint_ip: currState}`` where ``currState`` is the
        LoxiLB ``EndPointGetEntry.currState`` (``"ok"`` / ``"nok"`` / ``"red"``)
        read from the LB's loxilb endpoint table. HeartbeatService translates
        this into per-member operating_status.

        Concrete default: ``{}`` (no per-member health) — strategies that run a
        reachable loxilb endpoint table (e.g. AmphoraStyle) override this. A
        ``{}`` return makes HeartbeatService's member-feedback a no-op.
        """
        return {}

    def list_live_lb_ids(self) -> set:
        """Return the set of bare lb_ids backed by a live LoxiLB instance (#46).

        Used by HeartbeatService to enumerate EVERY live LB regardless of the
        Octavia create order. The mapping-store enumeration only sees LBs that
        wrote an ``octavia_resource_type=='loadbalancer'`` row, which the
        standard empty-LB-then-add-listener flow never does — so per-member
        operating_status never converged (Bug #46). Strategies that own the
        LoxiLB lifecycle (e.g. AmphoraStyle, which names each VM
        ``loxilb-{lb_id}``) override this to return the real bare lb_ids.

        Concrete default: ``set()`` — strategies without an enumerable backend
        (e.g. ExternalCluster) fall back to the mapping-store enumeration only.

        Returns:
            set[str]: bare Octavia lb_ids with a live backend.
        """
        return set()

    def failover(self, lb_id: str) -> None:
        """Concrete default: raise DriverError (CONTRACT-07).

        Concrete strategies that support failover (e.g.
        ``ExternalClusterStrategy`` for EXT-03) MUST override this method.
        """
        raise driver_exceptions.DriverError(
            user_fault_string=(
                "Failover is not supported by the active LoxiLB deployment topology."
            ),
            operator_fault_string=(
                f"BackendStrategy {type(self).__name__} did not override failover(). "
                "See CONTRACT-07."
            ),
        )
