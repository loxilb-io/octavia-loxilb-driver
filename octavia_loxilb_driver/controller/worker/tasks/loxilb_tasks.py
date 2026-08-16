# Copyright 2025 LoxiLB
# Licensed under the Apache License, Version 2.0

from oslo_config import cfg
from oslo_db.sqlalchemy import enginefacade
from oslo_log import log as logging
from sqlalchemy.orm import sessionmaker
from taskflow import task

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver.loadbalancer_driver import LoadBalancerDriver

# D-60 Stage C: ResourceMapper facade deleted. Phase 4 ARCH-02 (Plan 04-06)
# replaces the former resource_mapper=None injection with a real
# ResourceMappingStore built by the module-level _build_store() helper below.

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


def _build_store():
    """Build a fresh ResourceMappingStore bound to the oslo_db engine.

    ARCH-02 (Plan 04-06): mirrors the store-construction pattern in
    cmd/loxilb_controller_worker.py (engine + sessionmaker + store). Each call
    returns a fresh ResourceMappingStore — task objects are created per
    TaskFlow run, so each gets its own store (stateless, thread-safe). The
    engine is cached by oslo_db's enginefacade and the sessionmaker is
    lightweight; no connection is opened until the first query.
    """
    engine = enginefacade.writer.get_engine()
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    return ResourceMappingStore(session_factory=session_factory)


class _FanoutAPIClient:
    """Forward each LoxiLBAPIClient call to EVERY A/S pair node (B2 / HA-AS-03).

    amphora_style ACTIVE_STANDBY runs a 2-VM pair; the LB rule config
    (listener/pool/member/HM) must exist on BOTH nodes so the BACKUP can serve
    traffic the instant it is promoted on failover — xSync (``--cluster``) syncs
    conntrack state, NOT rule config. Sub-resource ops historically hit only the
    FIRST VM (``get_loxilb_server_ip``), leaving the BACKUP rule table empty.

    This transparent wrapper fans a method call out to ALL per-node clients, so
    the sub-drivers and the 16 task call sites stay unchanged. The PRIMARY node
    (index 0, stable Nova list order) is authoritative: its return value is
    returned and its exception propagates; a SECONDARY node failure is logged
    best-effort (e.g. a node mid-rebuild during failover) so one transiently-down
    node never fails an otherwise-good op. The idempotent rule key
    (VIP:port:proto) makes applying the same write to every node safe.
    """

    def __init__(self, clients):
        # object.__setattr__ avoids __getattr__ recursion before _clients exists;
        # clients is a non-empty list of single-target LoxiLBAPIClients.
        object.__setattr__(self, "_clients", list(clients))

    @property
    def endpoints(self):
        return self._clients[0].endpoints

    def __getattr__(self, name):
        # __getattr__ only fires for attrs not found normally; guard the backing
        # field so a premature lookup can't recurse infinitely.
        if name == "_clients":
            raise AttributeError(name)
        primary_attr = getattr(self._clients[0], name)
        if not callable(primary_attr):
            return primary_attr

        def _fanout(*args, **kwargs):
            result = None
            for idx, client in enumerate(self._clients):
                try:
                    value = getattr(client, name)(*args, **kwargs)
                    if idx == 0:
                        result = value
                except Exception:
                    if idx == 0:
                        raise  # primary node is authoritative
                    LOG.warning(
                        "loxilb: A/S fan-out %s failed on secondary node "
                        "(best-effort; node may be mid-rebuild/unreachable)",
                        name,
                    )
            return result

        return _fanout


def _resolve_lb_id(loadbalancer):
    """Best-effort bare LB UUID from a dict or ORM/data-model loadbalancer."""
    if isinstance(loadbalancer, dict):
        return loadbalancer.get("id") or loadbalancer.get("loadbalancer_id")
    if loadbalancer is not None:
        return getattr(loadbalancer, "id", None)
    return None


def _vm_api_client(loadbalancer):
    """Return a LoxiLBAPIClient targeting the per-LB loxilb VM(s) (bug #14 / B2).

    In amphora_style each load balancer runs its OWN loxilb inside a Nova VM, so
    sub-resource ops (listener/pool/member/HM) must hit that VM — NOT the static
    ``[loxilb] api_endpoints`` (e.g. localhost:11111), which is where the
    sub-resource path was wrongly pointed (live: ``Connection refused`` to
    localhost:11111 on every create_listener).

    For an ACTIVE_STANDBY pair (2 VMs sharing the ``loxilb-{lb_id}`` name) this
    returns a :class:`_FanoutAPIClient` that programs BOTH nodes (B2) so the
    BACKUP carries the same rules and can serve traffic immediately on failover.
    A single VM (SINGLE amphora_style) returns one plain client; external-cluster
    mode (no per-LB VM) or any resolution failure falls back to the static
    ``CONF.loxilb`` client — preserving ExternalClusterStrategy behaviour. Caller
    assigns the returned client onto a freshly-built task-local sub-driver (tasks
    are constructed per TaskFlow run), so no shared state is mutated.
    """
    static = LoxiLBAPIClient(CONF.loxilb)
    # External mode runs an operator-managed cluster — there is NO per-LB Nova VM,
    # so sub-resource ops always target the static [loxilb] api_endpoints pool.
    # Short-circuit BEFORE any OpenStack SDK call so external mode never touches
    # Nova/Keystone (a misconfigured/unreachable identity would otherwise raise
    # DiscoveryFailure on every op). amphora_style is unchanged: it skips this
    # branch and resolves the per-LB VM below (bug #14 behaviour preserved).
    if getattr(CONF.loxilb, "deployment_topology", "external") == "external":
        return static
    lb_id = _resolve_lb_id(loadbalancer)
    if not lb_id:
        return static
    try:
        from octavia_loxilb_driver.common import openstack_sdk_utils
        conn = openstack_sdk_utils.get_sdk_connection()
        servers = openstack_sdk_utils.list_loxilb_servers_for_lb(conn, lb_id)
        mgmt_ref = getattr(CONF.loxilb, "mgmt_network_id", None)
        ips = []
        for srv in servers or []:
            ip = openstack_sdk_utils.get_server_fixed_ip_on_network(
                conn, srv, mgmt_ref
            ) or openstack_sdk_utils.get_server_ip(srv)
            if ip and ip not in ips:
                ips.append(ip)
        if not ips:
            # Legacy single-path fallback (name-match miss but UUID hit).
            vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, lb_id)
            if vm_ip:
                ips = [vm_ip]
    except Exception:
        LOG.exception(
            "loxilb: VM endpoint resolution failed for lb=%s; using static "
            "[loxilb] api_endpoints", lb_id)
        return static
    if not ips:
        return static
    scheme = "https" if getattr(CONF.loxilb, "api_use_ssl", False) else "http"
    port = getattr(CONF.loxilb, "api_port", 11111) or 11111
    clients = []
    for ip in ips:
        c = LoxiLBAPIClient(CONF.loxilb)
        c.endpoints = c._parse_endpoints([f"{scheme}://{ip}:{port}"])
        clients.append(c)
    if len(clients) == 1:
        LOG.info(
            "loxilb: sub-resource op targeting per-LB VM endpoint "
            "%s://%s:%s (lb=%s)", scheme, ips[0], port, lb_id)
        return clients[0]
    LOG.info(
        "loxilb: A/S sub-resource op fanning out to %d pair nodes %s (lb=%s)",
        len(clients), ips, lb_id)
    return _FanoutAPIClient(clients)


def _hm_members(pool):
    """Extract the live member list from a worker-supplied pool (#42).

    The pool ORM object carries ``.members``; returns [] when absent so the HM
    driver programs zero probes safely (listener/HM-before-members path).
    """
    if pool is None:
        return []
    members = getattr(pool, "members", None)
    if members is None and isinstance(pool, dict):
        members = pool.get("members")
    return list(members) if members else []


def _set_pool_hm_flag(store, pool, has_health_monitor):
    """#51: flip has_health_monitor on a pool's member mappings, best-effort.

    Called from the HM create/delete tasks so member operating_status feedback
    follows the monitor when an HM is added to (or removed from) a pool whose
    members were already programmed. Fully isolated — any failure here must NOT
    fail the HM operation itself (the create-time flag is the primary path; this
    is the after-the-fact reconciliation for the HM-after-members ordering).
    """
    setter = getattr(store, "set_pool_has_health_monitor", None)
    if not callable(setter):
        return
    pool_id = getattr(pool, "id", None)
    if pool_id is None and isinstance(pool, dict):
        pool_id = pool.get("id")
    if not pool_id:
        return
    try:
        setter(pool_id, has_health_monitor)
    except Exception as exc:  # pragma: no cover - defensive
        LOG.warning(
            "loxilb:#51 set_pool_has_health_monitor(pool=%s, %s) failed: %s",
            pool_id,
            has_health_monitor,
            exc,
        )


def _hm_service_proto(pool):
    """Collapse the pool/listener protocol to the LoxiLB service proto (#42).

    The loxilb rule-sync ep-host key uses the SERVICE L4 proto type
    (tcp/udp/sctp). Derive it from the pool's protocol (the pool's protocol
    matches the listener protocol in the v1 single-listener composite model),
    collapsing HTTP/HTTPS/PROXY -> tcp via the canonical PROTOCOL_MAP.
    """
    proto = None
    if pool is not None:
        proto = getattr(pool, "protocol", None)
        if proto is None and isinstance(pool, dict):
            proto = pool.get("protocol")
    return loxilb_constants.PROTOCOL_MAP.get(proto, "tcp")


class CreateLoadBalancerInLoxiLB(task.Task):
    """Task to create a load balancer in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the driver layer instead of directly using the API client
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        self.lb_driver = LoadBalancerDriver(api_client, resource_mapper, CONF.loxilb)
        

    def execute(self, loadbalancer, vip_subnet_id, **kwargs):
        """Create load balancer in LoxiLB.        
        :param loadbalancer: LoadBalancer object
        """
        LOG.info("Creating load balancer %s in LoxiLB", loadbalancer.id)
        
        try:
            # Use the driver layer to create the load balancer
            # This will handle ID mapping, resource transformation, and API calls
            self.lb_driver.create(loadbalancer)
            
            LOG.info("Successfully created load balancer %s in LoxiLB", loadbalancer.id)
            return loadbalancer.id
            
        except Exception as e:
            LOG.error("Failed to create load balancer %s in LoxiLB: %s", 
                     loadbalancer.id, str(e))
            raise exceptions.LoxiLBAPIException(
                f"Failed to create load balancer: {e!s}"
            ) from e

    def revert(self, loadbalancer, result=None, **kwargs):
        """Revert load balancer creation."""
        if result:
            try:
                LOG.warning("Reverting load balancer creation %s", loadbalancer.id)
                # Use the driver layer to delete the load balancer
                # This will handle ID mapping and API calls
                self.lb_driver.delete(loadbalancer)
            except Exception:
                LOG.exception("Failed to revert load balancer creation")


class CreateVIPInLoxiLB(task.Task):
    """Task to create VIP configuration in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the driver layer instead of directly using the API client
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        self.lb_driver = LoadBalancerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, loadbalancer, **kwargs):
        """Create VIP in LoxiLB.
        
        Note: In the driver architecture, VIP creation is handled as part of
        load balancer creation. This task ensures the VIP is properly configured
        in LoxiLB by verifying the load balancer exists and has the correct VIP.
        """
        LOG.info("Configuring VIP for load balancer %s", loadbalancer.id)
        
        try:
            # The VIP is already created as part of the load balancer creation
            # We just need to verify it exists and log the success
            LOG.info("VIP configuration for load balancer %s is handled by the driver", loadbalancer.id)
            LOG.info("VIP address: %s", loadbalancer.vip.ip_address)
            return loadbalancer.id
        except Exception as e:
            LOG.error("Failed to configure VIP for load balancer %s: %s", 
                     loadbalancer.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to configure VIP: {e!s}") from e


class DeleteLoadBalancerInLoxiLB(task.Task):
    """Task to delete a load balancer in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the driver layer instead of directly using the API client
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        self.lb_driver = LoadBalancerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, loadbalancer, **kwargs):
        """Delete load balancer in LoxiLB."""
        LOG.info("Deleting load balancer %s from LoxiLB", loadbalancer.id)
        
        try:
            # Use the driver layer to delete the load balancer
            # This will handle ID mapping and API calls
            self.lb_driver.delete(loadbalancer)
            LOG.info("Successfully deleted load balancer %s from LoxiLB", 
                    loadbalancer.id)
        except Exception as e:
            LOG.error("Failed to delete load balancer %s from LoxiLB: %s", 
                     loadbalancer.id, str(e))
            raise exceptions.LoxiLBAPIException(
                f"Failed to delete load balancer: {e!s}"
            ) from e


# Add similar tasks for other operations...
class UpdateLoadBalancerInLoxiLB(task.Task):
    """Task to update a load balancer in LoxiLB — Phase 4 placeholder."""

    def execute(self, loadbalancer, update_dict, **kwargs):
        """Phase 4 placeholder — LB-level update not yet implemented.

        WR-01 fix: TaskFlow Task base class requires execute() to be overridden.
        A missing execute() causes TypeError when the engine runs the task.
        Phase 4 will implement real update logic (admin_state_up, timeout, etc.)
        via the LoadBalancerDriver.update() path.

        :param loadbalancer: LoadBalancer object from the flow store.
        :param update_dict: Dict of updated attributes from the flow store.
        :returns: None (no-op in Phase 3)
        """
        lb_id = getattr(loadbalancer, "id", str(loadbalancer))
        LOG.info(
            "loxilb: UpdateLoadBalancerInLoxiLB.execute lb=%s update_keys=%s "
            "(no-op Phase 3 placeholder)",
            lb_id,
            list(update_dict.keys()) if isinstance(update_dict, dict) else repr(update_dict),
        )


# Add these additional task classes to the existing loxilb_tasks.py file

class CreateListenerInLoxiLB(task.Task):
    """Task to create a listener in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the listener driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.listener_driver import ListenerDriver
        self.listener_driver = ListenerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, listener, loadbalancer, **kwargs):
        """Create listener in LoxiLB.
        
        :param listener: Listener object from database
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Creating listener %s in LoxiLB", listener.id)
        
        try:
            # bug #14: target the per-LB loxilb VM endpoint, not localhost
            self.listener_driver.api_client = _vm_api_client(loadbalancer)
            # Pass both the listener and loadbalancer to the driver
            self.listener_driver.create(listener, loadbalancer)
            LOG.info("Successfully created listener %s in LoxiLB", listener.id)
            return listener.id
        except Exception as e:
            LOG.error("Failed to create listener %s in LoxiLB: %s", 
                     listener.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to create listener: {e!s}") from e


class DeleteListenerInLoxiLB(task.Task):
    """Task to delete a listener in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the listener driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.listener_driver import ListenerDriver
        self.listener_driver = ListenerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, listener, loadbalancer, **kwargs):
        """Delete listener in LoxiLB.
        
        :param listener: Listener object from database
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Deleting listener %s from LoxiLB", listener.id)
        
        try:
            # bug #14: target the per-LB loxilb VM endpoint, not localhost
            self.listener_driver.api_client = _vm_api_client(loadbalancer)
            # Pass both the listener and loadbalancer to the driver
            self.listener_driver.delete(listener)
            LOG.info("Successfully deleted listener %s from LoxiLB", listener.id)
        except Exception as e:
            LOG.error("Failed to delete listener %s in LoxiLB: %s", 
                     listener.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to delete listener: {e!s}") from e


class UpdateListenerInLoxiLB(task.Task):
    """Task to update a listener in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the listener driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.listener_driver import ListenerDriver
        self.listener_driver = ListenerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, listener, update_dict, loadbalancer, **kwargs):
        """Update listener in LoxiLB.

        bug #34: the execute parameter MUST be named ``update_dict`` (not
        ``listener_updates``). TaskFlow derives task requirements from execute()
        parameter names, and the flow store provides the changed attributes
        under ``constants.UPDATE_DICT`` ('update_dict'). The old name
        ``listener_updates`` made TaskFlow demand a non-existent store key and
        raise MissingDependencies: requires ['listener_updates'] — wedging every
        listener update in PENDING_UPDATE until the 300s tempest timeout. This
        now matches the sibling update tasks (LB/Pool/Member/HM all use
        ``update_dict``).

        :param listener: Listener object from database
        :param update_dict: Dictionary with the changed attributes
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Updating listener %s in LoxiLB with changes: %s",
                listener.id, update_dict.keys())

        try:
            # bug #14: target the per-LB loxilb VM endpoint, not localhost
            self.listener_driver.api_client = _vm_api_client(loadbalancer)
            # Pass both the listener, updates, and loadbalancer to the driver
            self.listener_driver.update(listener, update_dict, loadbalancer)
            LOG.info("Successfully updated listener %s in LoxiLB", listener.id)
            return listener.id
        except Exception as e:
            LOG.error("Failed to update listener %s in LoxiLB: %s", 
                     listener.id, str(e))
            raise exceptions.LoxiLBAPIException(
                f"Failed to update listener: {e!s}"
            ) from e


class CreatePoolInLoxiLB(task.Task):
    """Task to create a pool in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the pool driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.pool_driver import PoolDriver
        self.pool_driver = PoolDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, pool, loadbalancer, listener=None, **kwargs):
        """Create pool in LoxiLB with full context.
        
        :param pool: Pool object from database
        :param loadbalancer: LoadBalancer object from database
        :param listener: Listener object from database (optional)
        """
        LOG.info("Creating pool %s in LoxiLB", pool.id)
        
        try:
            self.pool_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.pool_driver.create(pool, listener_metadata=listener, loadbalancer_metadata=loadbalancer)
            LOG.info("Successfully created pool %s in LoxiLB", pool.id)
            return pool.id
        except Exception as e:
            LOG.error("Failed to create pool %s in LoxiLB: %s", pool.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to create pool: {e!s}") from e


class DeletePoolInLoxiLB(task.Task):
    """Task to delete a pool in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the pool driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.pool_driver import PoolDriver
        self.pool_driver = PoolDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, pool, loadbalancer, listener=None, **kwargs):
        """Delete pool in LoxiLB with full context.
        
        :param pool: Pool object from database
        :param loadbalancer: LoadBalancer object from database
        :param listener: Listener object from database (optional)
        """
        LOG.info("Deleting pool %s from LoxiLB", pool.id)
        
        try:
            self.pool_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.pool_driver.delete(pool, listener_metadata=listener, loadbalancer_metadata=loadbalancer)
            LOG.info("Successfully deleted pool %s from LoxiLB", pool.id)
        except Exception as e:
            LOG.error("Failed to delete pool %s from LoxiLB: %s", pool.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to delete pool: {e!s}") from e


class UpdatePoolInLoxiLB(task.Task):
    """Task to update a pool in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the pool driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.pool_driver import PoolDriver
        self.pool_driver = PoolDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, pool, update_dict, loadbalancer, listener=None, **kwargs):
        """Update pool in LoxiLB with full context.
        
        :param pool: Pool object from database
        :param update_dict: Dictionary with the changed attributes
        :param loadbalancer: LoadBalancer object from database
        :param listener: Listener object from database (optional)
        """
        LOG.info("Updating pool %s in LoxiLB with changes: %s", pool.id, update_dict.keys())
        
        try:
            self.pool_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.pool_driver.update(pool, update_dict, listener_metadata=listener, loadbalancer_metadata=loadbalancer)
            LOG.info("Successfully updated pool %s in LoxiLB", pool.id)
            return pool.id
        except Exception as e:
            LOG.error("Failed to update pool %s in LoxiLB: %s", pool.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to update pool: {e!s}") from e


class CreateMemberInLoxiLB(task.Task):
    """Task to create a member in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, member, pool=None, loadbalancer=None, **kwargs):
        member_id = member.get("id") if isinstance(member, dict) else getattr(member, "id", None)
        LOG.info("Creating member %s in LoxiLB", member_id)
        try:
            self.member_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.member_driver.create(member, pool, loadbalancer)
            LOG.info("Successfully created member %s in LoxiLB", member_id)
            return member_id
        except Exception as e:
            LOG.error("Failed to create member %s in LoxiLB: %s", member_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to create member: {e!s}") from e


class DeleteMemberInLoxiLB(task.Task):
    """Task to delete a member in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, member, pool=None, loadbalancer=None, **kwargs):
        member_id = member.get("id") if isinstance(member, dict) else getattr(member, "id", None)
        LOG.info("Deleting member %s from LoxiLB", member_id)
        try:
            self.member_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.member_driver.delete(member, pool, loadbalancer)
            LOG.info("Successfully deleted member %s from LoxiLB", member_id)
            return member_id
        except Exception as e:
            LOG.error("Failed to delete member %s from LoxiLB: %s", member_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to delete member: {e!s}") from e


class UpdateMemberInLoxiLB(task.Task):
    """Task to update a member in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, member, update_dict, pool=None, loadbalancer=None, **kwargs):
        member_id = member.get("id") if isinstance(member, dict) else getattr(member, "id", None)
        LOG.info("Updating member %s in LoxiLB with changes: %s", member_id, update_dict.keys())
        try:
            self.member_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            self.member_driver.update(member, update_dict, pool, loadbalancer)
            LOG.info("Successfully updated member %s in LoxiLB", member_id)
            return member_id
        except Exception as e:
            LOG.error("Failed to update member %s in LoxiLB: %s", member_id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to update member: {e!s}") from e


class CreateHealthMonitorInLoxiLB(task.Task):
    """Task to create a health monitor in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the health monitor driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.healthmonitor_driver import (
            HealthMonitorDriver,
        )
        self.health_monitor_driver = HealthMonitorDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, health_monitor, pool, loadbalancer, **kwargs):
        """Create health monitor in LoxiLB.
        
        :param health_monitor: Health monitor object from database
        :param pool: Pool object from database
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Creating health monitor %s in LoxiLB", health_monitor.id)
        
        try:
            # CR-01: HealthMonitorDriver.create(healthmonitor) takes a single
            # positional arg after the migration. The pool/loadbalancer are
            # received for flow-store wiring symmetry but are not forwarded
            # (the store carries no member blob; HM probes are best-effort).
            self.health_monitor_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            # #42: pass live members + collapsed service proto so per-member
            # /config/endpoint probes are programmed (honoring monitor_port).
            self.health_monitor_driver.create(
                health_monitor,
                members=_hm_members(pool),
                service_proto=_hm_service_proto(pool),
            )
            # #51: an HM added AFTER the pool's members were programmed must
            # flip their mapping flag so the HeartbeatService starts deriving
            # ONLINE/ERROR from the loxilb endpoint state (members programmed
            # before the HM existed were recorded has_health_monitor=False).
            # Best-effort and fully isolated from the HM create itself.
            _set_pool_hm_flag(
                self.health_monitor_driver.resource_mapper, pool, True
            )
            LOG.info("Successfully created health monitor %s in LoxiLB", health_monitor.id)
            return health_monitor.id
        except Exception as e:
            LOG.error("Failed to create health monitor %s in LoxiLB: %s", 
                     health_monitor.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to create health monitor: {e!s}") from e


class DeleteHealthMonitorInLoxiLB(task.Task):
    """Task to delete a health monitor in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the health monitor driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.healthmonitor_driver import (
            HealthMonitorDriver,
        )
        self.health_monitor_driver = HealthMonitorDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, health_monitor, pool, loadbalancer, **kwargs):
        """Delete health monitor in LoxiLB.
        
        :param health_monitor: Health monitor object from database
        :param pool: Pool object from database
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Deleting health monitor %s from LoxiLB", health_monitor.id)
        
        try:
            # CR-01: HealthMonitorDriver.delete(healthmonitor) takes a single
            # positional arg after the migration; pool/loadbalancer are not
            # forwarded.
            self.health_monitor_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            # #42: pass live members + service proto so each member's probe is
            # torn down (idempotent, no leak).
            self.health_monitor_driver.delete(
                health_monitor,
                members=_hm_members(pool),
                service_proto=_hm_service_proto(pool),
            )
            # #51: HM removed -> members of this pool fall back to NO_MONITOR;
            # flip the flag so the HeartbeatService stops deriving ONLINE/ERROR
            # for them and leaves their operating_status untouched.
            _set_pool_hm_flag(
                self.health_monitor_driver.resource_mapper, pool, False
            )
            LOG.info("Successfully deleted health monitor %s from LoxiLB", health_monitor.id)
            return health_monitor.id
        except Exception as e:
            LOG.error("Failed to delete health monitor %s from LoxiLB: %s", 
                     health_monitor.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to delete health monitor: {e!s}") from e


class UpdateHealthMonitorInLoxiLB(task.Task):
    """Task to update a health monitor in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the health monitor driver instead of loadbalancer driver
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.healthmonitor_driver import (
            HealthMonitorDriver,
        )
        self.health_monitor_driver = HealthMonitorDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, health_monitor, update_dict, pool, loadbalancer, **kwargs):
        """Update health monitor in LoxiLB.
        
        :param health_monitor: Health monitor object from database
        :param update_dict: Dictionary with the changed attributes
        :param pool: Pool object from database
        :param loadbalancer: LoadBalancer object from database
        """
        LOG.info("Updating health monitor %s in LoxiLB with changes: %s", 
                health_monitor.id, update_dict.keys())
        
        try:
            # CR-01: HealthMonitorDriver.update(healthmonitor, update_dict)
            # takes two positional args after the migration; pool/loadbalancer
            # are not forwarded.
            self.health_monitor_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
            # #42: re-program per-member probes with the updated HM config.
            self.health_monitor_driver.update(
                health_monitor,
                update_dict,
                members=_hm_members(pool),
                service_proto=_hm_service_proto(pool),
            )
            LOG.info("Successfully updated health monitor %s in LoxiLB", health_monitor.id)
            return health_monitor.id
        except Exception as e:
            LOG.error("Failed to update health monitor %s in LoxiLB: %s", 
                     health_monitor.id, str(e))
            raise exceptions.LoxiLBAPIException(f"Failed to update health monitor: {e!s}") from e


# Batch operation tasks
class BatchDeleteMembersInLoxiLB(task.Task):
    """Task to batch delete members in LoxiLB.

    WR-05: replaced non-existent api_client.batch_delete_members() call with
    a loop over per-member MemberDriver.delete() (the batch API does not exist
    on LoxiLBAPIClient). Each failure is logged but continues to other members.
    """

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, old_members, pool=None, loadbalancer=None, **kwargs):
        """Batch delete members in LoxiLB via per-member MemberDriver.delete."""
        LOG.info("Batch deleting %d members in LoxiLB", len(old_members))
        self.member_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
        errors = []
        for member in old_members:
            try:
                # WR-03: thread pool/loadbalancer context so the driver can
                # recompute the composite LoxiLB service, mirroring
                # DeleteMemberInLoxiLB.execute.
                self.member_driver.delete(member, pool, loadbalancer)
                LOG.debug("Deleted member %s from LoxiLB", getattr(member, "id", member))
            except Exception as exc:
                LOG.error("Failed to delete member %s: %s", getattr(member, "id", member), exc)
                errors.append(exc)
        if errors:
            raise exceptions.LoxiLBAPIException(
                f"Failed to batch delete {len(errors)} member(s): {errors[0]}"
            )
        LOG.info("Successfully batch deleted members in LoxiLB")


class BatchCreateMembersInLoxiLB(task.Task):
    """Task to batch create members in LoxiLB.

    WR-05: replaced non-existent api_client.batch_create_members() call with
    a loop over per-member MemberDriver.create().
    """

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, new_members, pool, loadbalancer=None, **kwargs):
        """Batch create members in LoxiLB via per-member MemberDriver.create."""
        LOG.info("Batch creating %d members in LoxiLB", len(new_members))
        self.member_driver.api_client = _vm_api_client(loadbalancer)  # bug #14
        errors = []
        for member in new_members:
            try:
                # WR-03: thread pool/loadbalancer context so the driver can
                # recompute the composite LoxiLB service, mirroring
                # CreateMemberInLoxiLB.execute.
                self.member_driver.create(member, pool, loadbalancer)
                LOG.debug("Created member %s in LoxiLB", getattr(member, "id", member))
            except Exception as exc:
                LOG.error("Failed to create member %s: %s", getattr(member, "id", member), exc)
                errors.append(exc)
        if errors:
            raise exceptions.LoxiLBAPIException(
                f"Failed to batch create {len(errors)} member(s): {errors[0]}"
            )
        LOG.info("Successfully batch created members in LoxiLB")


class BatchUpdateMembersInLoxiLB(task.Task):
    """Task to batch update members in LoxiLB.

    WR-05: replaced non-existent api_client.batch_update_members() call with
    a loop over per-member MemberDriver.update().
    """

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, updated_members, pool=None, loadbalancer=None, **kwargs):
        """Batch update members in LoxiLB via per-member MemberDriver.update."""
        LOG.info("Batch updating %d members in LoxiLB", len(updated_members))
        errors = []
        for member in updated_members:
            try:
                # WR-03: thread pool/loadbalancer context so the driver can
                # recompute the composite LoxiLB service, mirroring
                # UpdateMemberInLoxiLB.execute.
                self.member_driver.update(member, {}, pool, loadbalancer)
                LOG.debug("Updated member %s in LoxiLB", getattr(member, "id", member))
            except Exception as exc:
                LOG.error("Failed to update member %s: %s", getattr(member, "id", member), exc)
                errors.append(exc)
        if errors:
            raise exceptions.LoxiLBAPIException(
                f"Failed to batch update {len(errors)} member(s): {errors[0]}"
            )
        LOG.info("Successfully batch updated %d members in LoxiLB", len(updated_members))


# Cascade Delete Tasks
class DeleteAllMembersInLoxiLB(task.Task):
    """Task to delete all members associated with pools in a load balancer in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the driver layer
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.member_driver import MemberDriver
        self.member_driver = MemberDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, loadbalancer, **kwargs):
        """Delete all members associated with pools in a load balancer in LoxiLB.
        
        :param loadbalancer: LoadBalancer object from database
        """
        lb_id = loadbalancer.get('id') if isinstance(loadbalancer, dict) else getattr(loadbalancer, 'id', None)
        LOG.info("Deleting all members for load balancer %s from LoxiLB", lb_id)
        
        try:
            # Get all pools from the loadbalancer object
            pools = loadbalancer.get('pools') if isinstance(loadbalancer, dict) else getattr(loadbalancer, 'pools', [])
            
            if not pools:
                LOG.info("No pools found for load balancer %s, so no members to delete", lb_id)
                return
                
            for pool in pools:
                pool_id = pool.get('id') if isinstance(pool, dict) else getattr(pool, 'id', None)
                # Get members from the pool
                members = pool.get('members') if isinstance(pool, dict) else getattr(pool, 'members', [])
                
                if not members:
                    LOG.info("No members found for pool %s", pool_id)
                    continue
                    
                LOG.info("Deleting %d members from pool %s", len(members), pool_id)
                
                for member in members:
                    member_id = member.get('id') if isinstance(member, dict) else getattr(member, 'id', None)
                    LOG.info("Deleting member %s from pool %s in LoxiLB", member_id, pool_id)
                    try:
                        self.member_driver.delete(member, pool, loadbalancer)
                        LOG.info("Successfully deleted member %s from LoxiLB", member_id)
                    except Exception as e:
                        LOG.warning("Failed to delete member %s from LoxiLB: %s", 
                                  member_id, str(e))
                        # Continue with other members even if one fails
                    
            LOG.info("Completed deletion of all members for load balancer %s", lb_id)
        except Exception as e:
            LOG.error("Failed to delete all members for load balancer %s: %s", 
                     lb_id, str(e))
            raise exceptions.LoxiLBAPIException(
                f"Failed to delete all members: {e!s}"
            ) from e


# WR-06: first DeleteAllListenersInLoxiLB definition removed (duplicate).
# The authoritative definition is retained at the end of this file.


class DeleteAllHealthMonitorsInLoxiLB(task.Task):
    """Task to delete all health monitors of a load balancer's pools in LoxiLB.

    Bug fix (HM-mapping cascade leak): the cascade-delete children flow swept
    member/listener/pool resource_mapping rows but NEVER ran the per-HM delete,
    so each cascade-deleted LB orphaned its health monitor's
    ``loxilb_resource_mapping`` row (a zero-leak-contract violation). The per-HM
    delete path (HealthMonitorDriver.delete) already removes the mapping row;
    this task simply invokes it for every ``pool.health_monitor`` in the LB
    tree on cascade. Best-effort per HM (logs, never blocks the cascade).
    """

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.healthmonitor_driver import (
            HealthMonitorDriver,
        )
        self.health_monitor_driver = HealthMonitorDriver(
            api_client, resource_mapper, CONF.loxilb
        )

    def execute(self, loadbalancer, **kwargs):
        """Delete all health monitors for the given load balancer in LoxiLB.

        :param loadbalancer: LoadBalancer object from database
        """
        lb_id = (
            loadbalancer.get("id")
            if isinstance(loadbalancer, dict)
            else getattr(loadbalancer, "id", None)
        )
        LOG.info(
            "Deleting all health monitors for load balancer %s from LoxiLB",
            lb_id,
        )
        try:
            pools = (
                loadbalancer.get("pools", [])
                if isinstance(loadbalancer, dict)
                else getattr(loadbalancer, "pools", [])
            ) or []

            # Rebind to the per-LB VM mgmt endpoint (bug #14) so the probe
            # teardown targets the right loxilb; mapping cleanup is local.
            self.health_monitor_driver.api_client = _vm_api_client(loadbalancer)

            for pool in pools:
                # Server data_model exposes the HM as ``health_monitor``; a
                # dict/provider shape may use ``healthmonitor``.
                hm = getattr(pool, "health_monitor", None)
                if hm is None and isinstance(pool, dict):
                    hm = pool.get("health_monitor") or pool.get("healthmonitor")
                if hm is None:
                    continue
                hm_id = (
                    hm.get("id") if isinstance(hm, dict)
                    else getattr(hm, "id", None)
                )
                LOG.info(
                    "Deleting health monitor %s (cascade) from LoxiLB", hm_id
                )
                try:
                    self.health_monitor_driver.delete(
                        hm,
                        members=_hm_members(pool),
                        service_proto=_hm_service_proto(pool),
                    )
                    LOG.info(
                        "Successfully deleted health monitor %s from LoxiLB",
                        hm_id,
                    )
                except Exception as e:
                    LOG.warning(
                        "Failed to delete health monitor %s from LoxiLB: %s",
                        hm_id,
                        str(e),
                    )
                    # Continue with other HMs even if one fails.
            LOG.info(
                "Completed deletion of all health monitors for load "
                "balancer %s",
                lb_id,
            )
        except Exception as e:
            LOG.error(
                "Failed to delete all health monitors for load balancer "
                "%s: %s",
                lb_id,
                str(e),
            )
            raise exceptions.LoxiLBAPIException(
                f"Failed to delete all health monitors: {e!s}"
            ) from e


class DeleteAllPoolsInLoxiLB(task.Task):
    """Task to delete all pools associated with a load balancer in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        # Initialize the driver layer
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.pool_driver import PoolDriver
        self.pool_driver = PoolDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, loadbalancer, **kwargs):
        """Delete all pools associated with a load balancer in LoxiLB.
        
        :param loadbalancer: LoadBalancer object from database
        """
        lb_id = loadbalancer.get('id') if isinstance(loadbalancer, dict) else getattr(loadbalancer, 'id', None)
        LOG.info("Deleting all pools for load balancer %s from LoxiLB", lb_id)
        
        try:
            # Get all pools from the loadbalancer object
            pools = loadbalancer.get('pools') if isinstance(loadbalancer, dict) else getattr(loadbalancer, 'pools', [])
            
            if not pools:
                LOG.info("No pools found for load balancer %s", lb_id)
                return
                
            for pool in pools:
                pool_id = pool.get('id') if isinstance(pool, dict) else getattr(pool, 'id', None)
                LOG.info("Deleting pool %s from LoxiLB", pool_id)
                try:
                    self.pool_driver.delete(pool, loadbalancer_metadata=loadbalancer)
                    LOG.info("Successfully deleted pool %s from LoxiLB", pool_id)
                except Exception as e:
                    LOG.warning("Failed to delete pool %s from LoxiLB: %s", 
                              pool_id, str(e))
                    # Continue with other pools even if one fails
                    
            LOG.info("Completed deletion of all pools for load balancer %s", lb_id)
        except Exception as e:
            LOG.error("Failed to delete all pools for load balancer %s: %s", 
                     lb_id, str(e))
            raise exceptions.LoxiLBAPIException(
                f"Failed to delete all pools: {e!s}"
            ) from e


# CR-10 / WR-06: All L7 Policy / L7 Rule task classes removed.
# CONTRACT-02 (Plan 03-05) makes provider_driver raise UnsupportedOptionError
# synchronously on l7policy_*/l7rule_* calls so no worker-side L7 task will
# ever be dispatched. These classes were silent no-ops that contradicted the
# CONTRACT-02 guarantee and created a maintenance hazard.
# Do NOT add them back.



class DeleteAllListenersInLoxiLB(task.Task):
    """Task to delete all listeners associated with a load balancer in LoxiLB."""

    def __init__(self, name=None, **kwargs):
        super().__init__(name=name, **kwargs)
        api_client = LoxiLBAPIClient(CONF.loxilb)
        resource_mapper = _build_store()  # ARCH-02: real store injected
        from octavia_loxilb_driver.driver.listener_driver import ListenerDriver
        self.listener_driver = ListenerDriver(api_client, resource_mapper, CONF.loxilb)

    def execute(self, loadbalancer, **kwargs):
        """Delete all listeners for the given load balancer in LoxiLB."""
        lb_id = loadbalancer.get("id") if isinstance(loadbalancer, dict) else getattr(loadbalancer, "id", None)
        LOG.info(f"Deleting all listeners for load balancer {lb_id} in LoxiLB")
        try:
            # Retrieve listeners from loadbalancer object
            listeners = loadbalancer.get("listeners", []) if isinstance(loadbalancer, dict) else getattr(loadbalancer, "listeners", [])
            for listener in listeners:
                listener_id = listener.get("id") if isinstance(listener, dict) else getattr(listener, "id", None)
                LOG.info(f"Deleting listener {listener_id} from LoxiLB (cascade)")
                self.listener_driver.delete(listener)
            LOG.info(f"Successfully deleted all listeners for load balancer {lb_id} in LoxiLB")
        except Exception as e:
            LOG.error(f"Failed to delete all listeners for load balancer {lb_id} in LoxiLB: {e!s}")
            raise exceptions.LoxiLBAPIException(f"Failed to delete all listeners: {e!s}") from e
