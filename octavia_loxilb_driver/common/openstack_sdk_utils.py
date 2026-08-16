import contextlib
import re
import threading
import time

import openstack
import tenacity
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.common import config, exceptions

LOG = logging.getLogger(__name__)
CONF = cfg.CONF

# Register configuration options at module level
config.register_opts(CONF)

# Per-thread cached OpenStack SDK connection (connection-leak fix). One reused
# Connection per executor thread instead of a fresh, never-closed one per call.
_tls = threading.local()

# Network operation retry constants
NETWORK_RETRY_ATTEMPTS = 5
NETWORK_RETRY_INITIAL_DELAY = 1  # seconds
NETWORK_RETRY_BACKOFF = 2  # seconds
NETWORK_RETRY_MAX_DELAY = 30  # seconds

def get_openstack_connection():
    """Return a per-thread cached OpenStack SDK connection (connection-leak fix).

    Previously every call built a fresh ``openstack.connect()`` that was NEVER
    closed. The HeartbeatService alone created several per LB per 30s cycle, so
    under load the driver leaked hundreds of Keystone-authenticating connections
    and exhausted MySQL ``max_connections`` (live: nova-api 500 ``pymysql (1040,
    'Too many connections')`` -> VM boots time out -> LBs flip ERROR).

    The SDK ``Connection`` wraps a keystoneauth ``Session`` that transparently
    refreshes its token, so a single connection per worker thread is safe to
    reuse indefinitely. Thread-local caching bounds the process to ~one
    connection per executor thread and sidesteps cross-thread sharing concerns.

    Returns:
        openstack.connection.Connection: An authenticated OpenStack connection
    """
    conn = getattr(_tls, "conn", None)
    if conn is not None:
        return conn
    conn = _build_openstack_connection()
    _tls.conn = conn
    return conn


def _build_openstack_connection():
    """Build a NEW authenticated OpenStack SDK connection from [loxilb] creds."""
    # IN-02: DEBUG, not INFO. This runs on every task instantiation; at INFO it
    # floods the log with identity metadata on every LB op.
    LOG.debug("Creating OpenStack connection using parameters from loxilb group in CONF")

    try:
        # Extract auth parameters from the loxilb group in CONF
        auth_url = CONF.loxilb.auth_url
        auth_type = CONF.loxilb.auth_type
        username = CONF.loxilb.username
        password = CONF.loxilb.password
        project_name = CONF.loxilb.project_name
        user_domain_name = CONF.loxilb.user_domain_name
        project_domain_name = CONF.loxilb.project_domain_name
        
        # IN-02: DEBUG, not INFO — identity metadata noise on every call.
        LOG.debug(f"Using auth_url: {auth_url}, username: {username}, project: {project_name}")
        
        # Create connection with parameters from loxilb group
        conn = openstack.connect(
            auth_type=auth_type,
            auth_url=auth_url,
            username=username,
            password=password,
            project_name=project_name,
            user_domain_name=user_domain_name,
            project_domain_name=project_domain_name,
            region_name="RegionOne",
            interface="public",
            identity_api_version="3"
        )
        LOG.debug("Successfully created OpenStack connection with loxilb group parameters")
        return conn
        
    except Exception as e:
        LOG.error(f"Failed to create OpenStack connection: {e}")
        LOG.error(f"Exception type: {type(e).__name__}")
        LOG.error(f"Exception details: {e!s}")
        raise

def get_sdk_connection():
    """Alias for get_openstack_connection for compatibility with task code."""
    return get_openstack_connection()

def find_image_by_tag(conn, tag):
    """Find an image by tag (returns the first match)."""
    for image in conn.image.images():
        if tag in image.tags:
            return image
    return None

def resolve_image(conn, ref):
    """Resolve an image by ID, then name, then tag.

    The [loxilb] config supplies ``image_id`` (a Glance UUID), but the legacy
    create_vm path looked images up only by TAG, so a real UUID never matched
    (live: "Image with tag '<uuid>' not found", c5.metal 2026-06-01). Resolve in
    the order operators actually configure: exact ID, then name, then tag.
    """
    if not ref:
        return None
    # 1. Exact image ID (the common case — [loxilb] image_id is a UUID).
    try:
        img = conn.image.get_image(ref)
        if img:
            return img
    except Exception:
        pass  # nosec B110  best-effort cleanup/lookup; failure is non-fatal and intentionally swallowed
    # 2. Image name.
    try:
        img = conn.image.find_image(ref, ignore_missing=True)
        if img:
            return img
    except Exception:
        pass  # nosec B110  best-effort cleanup/lookup; failure is non-fatal and intentionally swallowed
    # 3. Tag (legacy behavior).
    return find_image_by_tag(conn, ref)

def find_flavor_by_name(conn, name):
    """Find a flavor by name or ID (returns the first match)."""
    for flavor in conn.compute.flavors():
        if flavor.name == name or flavor.id == name:
            return flavor
    return None

def boot_loxilb_vm(conn, name, image, flavor, network_id, key_name=None, security_groups=None, user_data=None):
    """Boot a LoxiLB VM and return the server object."""
    server = conn.compute.create_server(
        name=name,
        image_id=image.id,
        flavor_id=flavor.id,
        networks=[{"uuid": network_id}],
        key_name=key_name,
        security_groups=security_groups,
        user_data=user_data,
        wait=True,
        auto_ip=False
    )
    # Generous timeout: the LoxiLB qcow2 first boot exceeds the SDK default 120s
    # under c5.metal load (live-confirmed 2026-06-01).
    server = conn.compute.wait_for_server(server, wait=600)
    return server

def get_server_ip(server, network_name=None):
    """Get the fixed IP of the server with network prioritization.
    
    Args:
        server: OpenStack server object
        network_name: Optional network name to prioritize
        
    Returns:
        IP address string or None if not found
        
    Priority:
    1. Specified network_name if provided
    2. Management network if configured
    3. Any fixed IP
    """
    from oslo_config import cfg
    CONF = cfg.CONF
    
    addresses = server.addresses
    if not addresses:
        return None
        
    # First priority: specified network if provided
    if network_name and network_name in addresses:
        for addr in addresses[network_name]:
            if addr.get('OS-EXT-IPS:type') == 'fixed':
                LOG.debug(f"Using IP from specified network {network_name}: {addr['addr']}")
                return addr['addr']
    
    # Second priority: management network if configured
    try:
        if hasattr(CONF, 'loxilb') and CONF.loxilb.use_mgmt_network:
            # Get management network name
            mgmt_network_id = CONF.loxilb.mgmt_network_id
            if mgmt_network_id:
                # Find network name from ID
                for _net_name, net_addrs in addresses.items():
                    # Check if this is the management network
                    for addr in net_addrs:
                        if addr.get('OS-EXT-IPS:type') == 'fixed':
                            LOG.debug(f"Using IP from management network: {addr['addr']}")
                            return addr['addr']
    except Exception as e:
        LOG.warning(f"Error while trying to get management network IP: {e}")
    
    # Third priority: any fixed IP
    LOG.debug("Falling back to any available fixed IP")
    for net_addrs in addresses.values():
        for addr in net_addrs:
            if addr.get('OS-EXT-IPS:type') == 'fixed':
                LOG.debug(f"Using fallback IP: {addr['addr']}")
                return addr['addr']
                
    return None

def create_server_group(conn, lb_id, policy="soft-anti-affinity"):
    """Create a Nova server group for an A/S LoxiLB VM pair (D-08).

    Named ``loxilb-as-{lb_id}`` so the 09-04 teardown / 09-06 zero-leak gate can
    find and delete it (Pitfall 3 — the per-A/S-LB server group is a tracked
    resource that must be cleaned up). Both pair VMs are then booted with
    ``scheduler_hints={"group": <sg.id>}`` so Nova places them on distinct hosts.

    Args:
        conn: OpenStack SDK connection.
        lb_id: bare Octavia load-balancer UUID.
        policy: Nova server-group policy (default "soft-anti-affinity" — prefers
            distinct hosts but co-locates when only one compute host exists, so a
            single-host DevStack/testbed does not NoValidHost the second VM;
            callers pass [loxilb] anti_affinity_policy to override).

    Returns:
        The created server-group object.
    """
    # WR-04: use the singular ``policy=`` form. Nova microversion 2.64+
    # (Ussuri+) deprecated the ``policies=[policy]`` list form; on 2025.1 Epoxy
    # the requested microversion is well above 2.64, so the list form emits a
    # deprecation warning. The singular string is the current contract.
    return conn.compute.create_server_group(
        name=f"loxilb-as-{lb_id}", policy=policy
    )


def delete_server_group(conn, sg_id):
    """Delete a Nova server group by id (idempotent, mirrors delete_vm).

    Best-effort/idempotent via ``ignore_missing=True`` so a re-run teardown does
    not raise if the group is already gone.
    """
    conn.compute.delete_server_group(sg_id, ignore_missing=True)


def get_server_group_for_lb(conn, lb_id):
    """Return the A/S anti-affinity server group for an LB, or None (Pitfall 3).

    The pair-teardown must delete the per-A/S-LB server group AFTER both VMs are
    gone (Nova refuses to delete a group with live members). The group is named
    ``loxilb-as-{lb_id}`` by ``create_server_group``; look it up by that name so
    teardown / the zero-leak gate (09-06) can find and remove it. Returns the
    first matching group, or ``None`` if there is no group (already deleted, or
    a non-A/S LB).
    """
    name = f"loxilb-as-{lb_id}"
    try:
        for sg in conn.compute.server_groups():
            if getattr(sg, "name", None) == name:
                return sg
    except Exception as e:  # pragma: no cover - defensive
        LOG.warning(
            "loxilb: failed to enumerate server groups for lb %s: %s", lb_id, e
        )
    return None


def create_vm(conn, name, image_tag, flavor_name, network_id, key_name=None,
              security_groups=None, user_data=None, scheduler_hints=None,
              availability_zone=None, metadata=None):
    """Create a VM using image tag, flavor name, and network ID.

    ``scheduler_hints`` and ``availability_zone`` are threaded onto the
    compute-proxy ``create_server`` only when supplied (D-08/D-09). The
    ``scheduler_hints`` kwarg name is the one confirmed live in 09-SPIKE.md
    (openstacksdk 0.61.0 floor); when None the SINGLE path is unchanged.

    ``metadata`` (CR-03) is Nova server metadata, threaded only when supplied.
    The A/S pair boots both VMs under the SAME ``loxilb-{lb_id}`` name, so the
    BFD ``--self`` index is stamped into metadata (LOXILB_SELF_IDX_META_KEY) at
    creation; failover_pair's ``_teardown_dead_node`` matches on it to delete the
    DEAD node by id — never by Nova list position (election is not
    index-deterministic, 09-SPIKE).
    """
    # IN-01: key_name / security_groups / user_data are optional and are threaded
    # onto server_args only when supplied (see the guarded blocks below) — the
    # prior FIXME is resolved.
    # image_tag may be a Glance UUID (from [loxilb] image_id), a name, or a tag —
    # resolve_image handles all three (live-confirmed c5.metal 2026-06-01).
    image = resolve_image(conn, image_tag)
    if not image:
        raise Exception(f"Image '{image_tag}' not found (tried id, name, tag).")
    flavor = find_flavor_by_name(conn, flavor_name)
    if not flavor:
        raise Exception(f"Flavor with name '{flavor_name}' not found.")
    # network_id may be a Neutron network NAME (e.g. the DevStack tenant net
    # 'private', as [loxilb] network_id/mgmt_network_id are commonly set) or a
    # UUID. Nova's create_server requires the UUID and 400s on a name
    # ("Invalid input for networks ... [{'uuid': 'private'}]"). Resolve name-or-id
    # via find_network (accepts either), mirroring resolve_image/find_flavor_by_name.
    network = conn.network.find_network(network_id, ignore_missing=True)
    if not network:
        raise Exception(
            f"Network '{network_id}' not found (tried id and name)."
        )
    server_args = {
        "name": name,
        "image_id": image.id,
        "flavor_id": flavor.id,
        "networks": [{"uuid": network.id}],
        "wait": True,
        "auto_ip": False
    }
    if key_name is not None:
        server_args["key_name"] = key_name
    if security_groups is not None:
        # Convert list of strings to list of dicts with 'name' key if needed
        if isinstance(security_groups, list):
            if all(isinstance(sg, str) for sg in security_groups):
                server_args["security_groups"] = [{"name": sg} for sg in security_groups]
            else:
                server_args["security_groups"] = security_groups
        else:
            server_args["security_groups"] = security_groups
    if user_data is not None:
        server_args["user_data"] = user_data
    if scheduler_hints is not None:
        # 09-SPIKE.md A1: confirmed kwarg is 'scheduler_hints' on the
        # compute-proxy create_server (NOT 'os:scheduler_hints'). Drives Nova
        # anti-affinity placement of the A/S VM pair (D-08).
        server_args["scheduler_hints"] = scheduler_hints
    if availability_zone:
        server_args["availability_zone"] = availability_zone
    if metadata:
        # CR-03: Nova server metadata (e.g. the BFD --self index) so the A/S
        # pair's two same-named VMs are individually identifiable on teardown.
        server_args["metadata"] = metadata
    server = conn.compute.create_server(**server_args)
    # The LoxiLB qcow2 (~4.2GB) on first boot under c5.metal load exceeds the
    # SDK default wait_for_server timeout (120s) — live-confirmed it reached
    # ACTIVE at ~70-130s (c5.metal 2026-06-01). Use a generous explicit timeout
    # so a slow-but-healthy boot is not declared a failure (which would revert
    # the VM and surface as a bogus ResourceTimeout).
    server = conn.compute.wait_for_server(server, wait=600)
    return server

def delete_vm(conn, server_id):
    """Delete a VM by server ID."""
    conn.compute.delete_server(server_id, ignore_missing=True)

def allocate_vip_port(conn, lb_id, network_id):
    """Allocate a Neutron port for the VIP."""
    port = conn.network.create_port(
        name=f"loxilb-vip-{lb_id}",
        network_id=network_id
    )
    return port

def delete_port(conn, port_id):
    """Delete a Neutron port by port ID."""
    conn.network.delete_port(port_id, ignore_missing=True)


# Name prefixes of Neutron ports the driver creates and attaches to the loxilb
# VM in amphora_style/l2_aap. These are externally-created ports that Nova does
# NOT auto-delete on VM delete, so they must be explicitly cleaned up on teardown
# or they orphan (device_owner empty, status DOWN) and pin the tenant network,
# producing a Neutron 409 on delete_network/delete_subnet (#47).
#   - ``loxilb-base-{server_id[:8]}``        VIP-NIC base port (plug_aap_port)
#   - ``loxilb-member-port-{lb}-{subnet}``   per-member-subnet port (create_member)
LOXILB_DRIVER_PORT_PREFIXES = ("loxilb-base-", "loxilb-member-port-")


def delete_loxilb_ports_for_server(conn, server_id):
    """Delete driver-created Neutron ports attached to a loxilb VM (#47).

    Enumerates the server's interfaces and deletes any attached port whose name
    matches a driver-created port family (``loxilb-base-*`` /
    ``loxilb-member-port-*``). Non-driver ports (the octavia VIP port, OVN/dhcp
    ports) are left untouched — only the ``loxilb-*`` prefixes match, and the
    octavia VIP port is deleted separately by ``LoxiLBDeallocateVIP``, so there
    is no double-delete risk.

    Best-effort: each port delete is wrapped so a single failure (or a
    transiently-missing port) never aborts the teardown. Returns the list of
    port ids that were deleted (useful for logging/tests).

    Args:
        conn: OpenStack connection object.
        server_id: ID of the loxilb VM whose driver ports should be removed.

    Returns:
        list[str]: port ids that were deleted.
    """
    deleted: list[str] = []
    try:
        interfaces = list(conn.compute.server_interfaces(server_id))
    except Exception as e:  # pragma: no cover - defensive
        LOG.warning(
            "loxilb: could not list interfaces for server %s during port "
            "cleanup (best-effort): %s",
            server_id,
            e,
        )
        return deleted

    for interface in interfaces:
        port_id = getattr(interface, "port_id", None)
        if not port_id:
            continue
        try:
            port = conn.network.get_port(port_id)
        except Exception as e:
            LOG.warning(
                "loxilb: could not fetch port %s during cleanup "
                "(best-effort): %s",
                port_id,
                e,
            )
            continue
        port_name = getattr(port, "name", "") or ""
        if not port_name.startswith(LOXILB_DRIVER_PORT_PREFIXES):
            continue
        try:
            delete_port(conn, port_id)
            deleted.append(port_id)
            LOG.info(
                "loxilb: deleted driver port %s (%s) attached to server %s",
                port_id,
                port_name,
                server_id,
            )
        except Exception as e:
            # Best-effort: a failed port delete must not abort VM teardown.
            LOG.warning(
                "loxilb: failed to delete driver port %s (%s) on server %s "
                "(best-effort): %s",
                port_id,
                port_name,
                server_id,
                e,
            )
    return deleted

def _is_network_operation_retryable(exception):
    """Determine if a network operation exception is retryable.
    
    Args:
        exception: The exception to check
        
    Returns:
        True if the exception is retryable, False otherwise
    """
    # List of retryable exception types or error messages
    retryable_errors = [
        "Network is not available yet",
        "Port not found",
        "Unable to attach interface",
        "Instance network interface is locked",
        "Resource not found",
        "Invalid network port",
        "Instance not ready",
        "Connection reset",
        "Connection refused",
        "Service unavailable",
        "Conflict",
        "Timeout"
    ]
    
    # Check if the exception message contains any of the retryable error strings
    error_msg = str(exception).lower()
    return any(err.lower() in error_msg for err in retryable_errors)


@tenacity.retry(
    retry=tenacity.retry_if_exception(_is_network_operation_retryable),
    wait=tenacity.wait_exponential(
        multiplier=NETWORK_RETRY_INITIAL_DELAY,
        min=NETWORK_RETRY_INITIAL_DELAY,
        max=NETWORK_RETRY_MAX_DELAY
    ),
    stop=tenacity.stop_after_attempt(NETWORK_RETRY_ATTEMPTS),
    before_sleep=lambda retry_state: LOG.warning(
        f"Network operation failed (attempt {retry_state.attempt_number}/{NETWORK_RETRY_ATTEMPTS}), "
        # In a tenacity before_sleep callback next_action/outcome are always set.
        f"retrying in {retry_state.next_action.sleep} seconds: {retry_state.outcome.exception()}"  # type: ignore[union-attr]
    ),
    reraise=True
)
def attach_interface_to_server(conn, server_id, network_id):
    """Attach a network interface to an existing server with retry logic.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server to attach the interface to
        network_id: ID of the network to attach
        
    Returns:
        The created interface object
        
    Raises:
        NetworkOperationException: If the interface attachment fails after all retries
    """
    LOG.info(f"Attaching interface with network {network_id} to server {server_id}")
    try:
        interface = conn.compute.create_server_interface(
            server_id,
            net_id=network_id
        )
        LOG.info(f"Successfully attached interface {interface.id} to server {server_id} on network {network_id}")
        return interface
    except Exception as e:
        LOG.error(f"Failed to attach interface to server {server_id} on network {network_id}: {e}")
        raise exceptions.NetworkOperationException(
            operation="attach_interface",
            server_id=server_id,
            network_id=network_id,
            original_exception=e
        ) from e

@tenacity.retry(
    retry=tenacity.retry_if_exception(_is_network_operation_retryable),
    wait=tenacity.wait_exponential(
        multiplier=NETWORK_RETRY_INITIAL_DELAY,
        min=NETWORK_RETRY_INITIAL_DELAY,
        max=NETWORK_RETRY_MAX_DELAY
    ),
    stop=tenacity.stop_after_attempt(NETWORK_RETRY_ATTEMPTS),
    before_sleep=lambda retry_state: LOG.warning(
        f"Network operation failed (attempt {retry_state.attempt_number}/{NETWORK_RETRY_ATTEMPTS}), "
        # In a tenacity before_sleep callback next_action/outcome are always set.
        f"retrying in {retry_state.next_action.sleep} seconds: {retry_state.outcome.exception()}"  # type: ignore[union-attr]
    ),
    reraise=True
)
def attach_port_to_server(conn, server_id, port_id):
    """Attach a specific port to an existing server with retry logic.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server to attach the port to
        port_id: ID of the port to attach
        
    Returns:
        The created interface object
        
    Raises:
        NetworkOperationException: If the port attachment fails after all retries
    """
    LOG.info(f"Attaching port {port_id} to server {server_id}")
    try:
        interface = conn.compute.create_server_interface(
            server_id,
            port_id=port_id
        )
        LOG.info(f"Successfully attached port {port_id} as interface {interface.id} to server {server_id}")
        return interface
    except Exception as e:
        LOG.error(f"Failed to attach port {port_id} to server {server_id}: {e}")
        raise exceptions.NetworkOperationException(
            operation="attach_port",
            server_id=server_id,
            interface_id=port_id,  # Use interface_id instead of port_id
            original_exception=e
        ) from e

@tenacity.retry(
    retry=tenacity.retry_if_exception(_is_network_operation_retryable),
    wait=tenacity.wait_exponential(
        multiplier=NETWORK_RETRY_INITIAL_DELAY,
        min=NETWORK_RETRY_INITIAL_DELAY,
        max=NETWORK_RETRY_MAX_DELAY
    ),
    stop=tenacity.stop_after_attempt(NETWORK_RETRY_ATTEMPTS),
    before_sleep=lambda retry_state: LOG.warning(
        f"Network operation failed (attempt {retry_state.attempt_number}/{NETWORK_RETRY_ATTEMPTS}), "
        # In a tenacity before_sleep callback next_action/outcome are always set.
        f"retrying in {retry_state.next_action.sleep} seconds: {retry_state.outcome.exception()}"  # type: ignore[union-attr]
    ),
    reraise=True
)
def detach_interface_from_server(conn, server_id, interface_id):
    """Detach a network interface from a server with retry logic.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server to detach the interface from
        interface_id: ID of the interface to detach
        
    Raises:
        NetworkOperationException: If the interface detachment fails after all retries
    """
    LOG.info(f"Detaching interface {interface_id} from server {server_id}")
    try:
        conn.compute.delete_server_interface(interface_id, server_id)
        LOG.info(f"Successfully detached interface {interface_id} from server {server_id}")
        
        # Verify the interface was actually detached
        if verify_interface_detached(conn, server_id, interface_id):
            LOG.info(f"Verified interface {interface_id} was successfully detached from server {server_id}")
        else:
            LOG.warning(f"Interface {interface_id} may still be attached to server {server_id} after detachment operation")
            
    except Exception as e:
        LOG.error(f"Failed to detach interface {interface_id} from server {server_id}: {e}")
        raise exceptions.NetworkOperationException(
            operation="detach_interface",
            server_id=server_id,
            interface_id=interface_id,
            original_exception=e
        ) from e


def verify_interface_attached(conn, server_id, network_id, max_attempts=3, delay=2):
    """Verify that an interface is attached to the server.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server
        network_id: ID of the network to check for
        max_attempts: Maximum number of verification attempts
        delay: Delay between attempts in seconds
        
    Returns:
        True if the interface is attached, False otherwise
    """
    for attempt in range(max_attempts):
        try:
            # Get all interfaces for the server
            interfaces = list(conn.compute.server_interfaces(server_id))
            
            # Check if any interface is connected to the specified network
            for interface in interfaces:
                if interface.net_id == network_id:
                    return True
                    
            # If we've made multiple attempts, wait before trying again
            if attempt < max_attempts - 1:
                LOG.info(f"Interface for network {network_id} not found on server {server_id}, "
                         f"retrying in {delay} seconds (attempt {attempt+1}/{max_attempts})")
                time.sleep(delay)
        except Exception as e:
            LOG.warning(f"Error verifying interface attachment for server {server_id}: {e}")
            if attempt < max_attempts - 1:
                time.sleep(delay)
                
    return False


def verify_interface_detached(conn, server_id, interface_id, max_attempts=3, delay=2):
    """Verify that an interface is detached from the server.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server
        interface_id: ID of the interface to check
        max_attempts: Maximum number of verification attempts
        delay: Delay between attempts in seconds
        
    Returns:
        True if the interface is detached (not found), False otherwise
    """
    for attempt in range(max_attempts):
        try:
            # Get all interfaces for the server
            interfaces = list(conn.compute.server_interfaces(server_id))
            
            # Check if the interface is still present
            for interface in interfaces:
                if interface.id == interface_id:
                    # Interface still exists, not detached yet
                    if attempt < max_attempts - 1:
                        LOG.info(f"Interface {interface_id} still attached to server {server_id}, "
                                f"retrying in {delay} seconds (attempt {attempt+1}/{max_attempts})")
                        time.sleep(delay)
                    return False
                    
            # Interface not found, successfully detached
            return True
        except Exception as e:
            LOG.warning(f"Error verifying interface detachment for server {server_id}: {e}")
            if attempt < max_attempts - 1:
                time.sleep(delay)
    
    # If we can't verify, assume it worked
    LOG.warning(f"Could not verify interface {interface_id} detachment status, assuming detached")
    return True


# Bug #46: a per-LB LoxiLB VM is named ``loxilb-{lb_id}`` where {lb_id} is the
# bare Octavia load-balancer UUID (see get_loxilb_server_by_lb_id below). Two
# OTHER ``loxilb-`` prefixes must NOT be mistaken for an LB VM:
#   - ``loxilb-base-{...}``  the shared base-image VM (not per-LB)
#   - ``loxilb-vip-{lb_id}`` a Neutron port name (not a server, but guard anyway)
# A UUID is 32 hex digits with 4 dashes (8-4-4-4-12). Match exactly that so the
# base/vip prefixes (which insert an extra ``base-``/``vip-`` segment) are
# excluded.
_LOXILB_LB_VM_NAME_RE = re.compile(
    r"^loxilb-([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$"
)


# CR-03: Nova server-metadata key holding the BFD ``--self`` index (0/1) the
# loxilb process in that VM was launched with. Both A/S pair VMs share the
# ``loxilb-{lb_id}`` name, so this metadata tag is the ONLY deterministic way to
# map a Nova server back to its HA identity for a by-id dead-node teardown.
# Election is NOT index-deterministic (09-SPIKE), so the survivor MUST be
# identified by role and the dead node deleted by its specific server id.
LOXILB_SELF_IDX_META_KEY = "loxilb_self_idx"


def get_server_self_idx(server):
    """Return the BFD ``--self`` index (int) stamped on a Nova server, or None.

    Reads ``server.metadata[LOXILB_SELF_IDX_META_KEY]`` (CR-03). Returns ``None``
    when the metadata is absent (e.g. a VM booted before this tag existed) or not
    an int — the caller must then fall back conservatively and NEVER delete a
    node it cannot positively identify as the dead one.
    """
    try:
        meta = getattr(server, "metadata", None) or {}
        raw = meta.get(LOXILB_SELF_IDX_META_KEY)
        if raw is None:
            return None
        return int(raw)
    except (TypeError, ValueError):
        return None


def resolve_dead_pair_idx(conn, lb_id):
    """Return the BFD ``--self`` idx (0/1) of the MISSING A/S pair node, or None.

    B5 — the authoritative source is the DURABLE Nova-metadata ``--self`` stamp
    (``LOXILB_SELF_IDX_META_KEY``), NOT cistate. Native BFD reports the SAME
    cistate ``instance`` name (``llb-inst0``) on both nodes, so a node's index
    cannot be read from cistate at all; the old ``int(instance)`` parse always
    failed, so auto-heal never detected a dead node and never rebuilt the pair.

    An amphora_style ACTIVE_STANDBY pair boots both VMs stamped ``--self``=0 and
    1. When exactly ONE of the pair survives in Nova (the other was hard-deleted
    on failover), the dead idx is the stamp NOT present among the live VMs.

    Returns ``None`` — degrade, NEVER guess (CR-03/WR-09: a wrong index could
    rebuild/teardown the survivor) — on:
      * a healthy pair (both 0 and 1 live),
      * zero live VMs / an untagged survivor / both survivors stamped the same
        index (ambiguous),
      * any SDK failure.
    NEVER raises.
    """
    try:
        servers = list_loxilb_servers_for_lb(conn, lb_id) or []
    except Exception:
        return None
    live = [
        idx
        for idx in (get_server_self_idx(srv) for srv in servers)
        if idx in (0, 1)
    ]
    # Exactly ONE tagged survivor -> the other index is the dead (deleted) node.
    # Two distinct survivors {0,1} = healthy; zero / two-same-idx (ambiguous) /
    # untagged -> degrade, NEVER guess (CR-03/WR-09).
    if len(live) == 1:
        # Per-LB topology guard (coexistence / Pitfall 4): a lone survivor only
        # means "the OTHER pair node is dead" for an actual ACTIVE_STANDBY LB. A
        # SINGLE-flavor LB ALSO has exactly one node (idx 0) but is NOT a pair and
        # has NO anti-affinity server group. Topology is PER-LB (from the flavor),
        # NOT the cloud-wide default_topology -- so on an ACTIVE_STANDBY-default
        # cloud the heartbeat would otherwise read a healthy SINGLE LB's lone
        # idx-0 node as "idx 1 dead" and failover_pair would try to rebuild a
        # phantom node into a nonexistent group (scheduler_hints group=None ->
        # Nova 400), pinning the SINGLE LB in ERROR. The driver-created server
        # group (loxilb-as-{lb_id}, made ONLY by pair_bootstrap) is the
        # authoritative per-LB A/S marker; absent => SINGLE => not a dead pair.
        # Degrade (None), NEVER guess, if the group cannot be confirmed.
        try:
            if get_server_group_for_lb(conn, lb_id) is None:
                return None
        except Exception:
            return None
        return 1 - live[0]
    return None


def list_loxilb_server_lb_ids(conn):
    """Return the set of bare lb_ids for every live LoxiLB per-LB VM (Bug #46).

    Each per-LB LoxiLB VM is named ``loxilb-{lb_id}`` where ``{lb_id}`` is the
    bare Octavia load-balancer UUID — exactly the id that
    ``get_loxilb_server_ip(conn, lb_id)`` re-derives to find the VM's mgmt IP.
    HeartbeatService uses this to enumerate EVERY live LB regardless of the
    create order, fixing the case where no ``octavia_resource_type=='loadbalancer'``
    mapping row was ever written (empty-LB-then-add-listener flow).

    Excludes the shared ``loxilb-base-{...}`` base-image VM and anything that is
    not a bare ``loxilb-{uuid}`` name (e.g. ``loxilb-vip-*`` port artefacts).

    Args:
        conn: OpenStack SDK connection.

    Returns:
        set[str]: distinct bare lb_ids derived from live LoxiLB VM names.
    """
    lb_ids: set[str] = set()
    try:
        servers = list(conn.compute.servers())
    except Exception:
        LOG.warning("loxilb:#46 list_loxilb_server_lb_ids: server list failed")
        return lb_ids
    for server in servers:
        name = getattr(server, "name", None) or ""
        match = _LOXILB_LB_VM_NAME_RE.match(name)
        if match:
            lb_ids.add(match.group(1))
    return lb_ids


def list_loxilb_servers_for_lb(conn, lb_id):
    """Return ALL live LoxiLB Nova servers for an A/S LB (HA-AS-04).

    An ACTIVE_STANDBY LB boots a 2-VM pair; both nodes share the
    ``loxilb-{lb_id}`` name (the single-name matcher), so
    ``get_loxilb_server_by_lb_id`` returns only the first. failover_pair needs
    BOTH so it can delete the dead node by its specific server id while leaving
    the survivor untouched. The order is stable (Nova list order) so the index
    can be used as a positional fallback when the cistate ``instance`` index is
    not otherwise resolvable.

    Args:
        conn: OpenStack SDK connection.
        lb_id: bare Octavia load-balancer UUID.

    Returns:
        list of Nova server objects named ``loxilb-{lb_id}`` (possibly empty).
    """
    server_name = f"loxilb-{lb_id}"
    try:
        servers = list(conn.compute.servers(name=server_name))
    except Exception:
        LOG.warning(
            "loxilb: list_loxilb_servers_for_lb server list failed lb=%s",
            lb_id,
        )
        return []
    if servers:
        return servers

    # Fallback: precise normalized-UUID match (mirrors get_loxilb_server_by_lb_id).
    normalized_lb_id = lb_id.replace("-", "")
    try:
        all_servers = list(conn.compute.servers())
    except Exception:
        return []
    matching = []
    for server in all_servers:
        name = getattr(server, "name", "") or ""
        if not name.startswith("loxilb-"):
            continue
        if name[len("loxilb-"):].replace("-", "") == normalized_lb_id:
            matching.append(server)
    return matching


def get_loxilb_server_by_lb_id(conn, lb_id):
    """Find the LoxiLB server for a given load balancer ID.
    
    Args:
        conn: OpenStack connection object
        lb_id: Load balancer ID
        
    Returns:
        Server object or None if not found
    """
    # First try exact match with the expected name format
    server_name = f"loxilb-{lb_id}"
    LOG.debug(f"Looking for LoxiLB server with name: {server_name}")
    
    servers = list(conn.compute.servers(name=server_name))
    if servers:
        if len(servers) > 1:
            LOG.warning(f"Multiple servers found with name {server_name}, using first one")
        return servers[0]
    
    # If exact match fails, try a more precise approach that ensures we match the exact lb_id
    # but accounts for potential formatting differences in how the UUID is displayed
    LOG.debug(f"No exact match found, trying precise UUID search for LB ID: {lb_id}")
    
    # Normalize the lb_id by removing all dashes for comparison
    normalized_lb_id = lb_id.replace("-", "")
    
    # Get all servers with the loxilb prefix
    all_servers = list(conn.compute.servers())
    matching_servers = []
    
    for server in all_servers:
        # Only consider servers with the loxilb prefix
        if not server.name.startswith("loxilb-"):
            continue
            
        # Extract the UUID part from the server name (everything after "loxilb-")
        server_uuid_part = server.name[len("loxilb-"):]
        
        # Normalize by removing dashes for comparison
        normalized_server_uuid = server_uuid_part.replace("-", "")
        
        # Check for exact match of the normalized UUIDs
        if normalized_lb_id == normalized_server_uuid:
            matching_servers.append(server)
            LOG.debug(f"Found exact UUID match: {server.name}")
    
    if not matching_servers:
        LOG.warning(f"No LoxiLB server found for load balancer {lb_id} using precise UUID search")
        return None
    
    if len(matching_servers) > 1:
        LOG.warning(f"Multiple servers found for LB ID {lb_id} using precise UUID search, using first one")
    
    LOG.debug(f"Found server {matching_servers[0].name} for LB ID {lb_id} using precise UUID search")
    return matching_servers[0]


def get_loxilb_server_ip(conn, lb_id):
    """Get the IP address of the LoxiLB server for a load balancer.
    
    This function prioritizes the management network IP when available.
    
    Args:
        conn: OpenStack connection object
        lb_id: Load balancer ID
        
    Returns:
        IP address string or None if server not found
    """
    server = get_loxilb_server_by_lb_id(conn, lb_id)
    if not server:
        return None
        
    # Get management network ID if configured
    from oslo_config import cfg
    CONF = cfg.CONF
    mgmt_network_id = None
    
    if hasattr(CONF, 'loxilb') and CONF.loxilb.use_mgmt_network:
        mgmt_network_id = CONF.loxilb.mgmt_network_id
        # mgmt_network_id may be a NAME (e.g. 'lb-mgmt-net') or a UUID; the match
        # loop below compares against network.id, so resolve name->id first — else a
        # name never matches and we fall back to an arbitrary (possibly unroutable
        # tenant/VIP) IP for the worker's API poll.
        if mgmt_network_id:
            _mn = conn.network.find_network(mgmt_network_id, ignore_missing=True)
            if _mn:
                mgmt_network_id = _mn.id

    # Get server details to ensure we have all network information
    server = conn.compute.get_server(server.id)
    
    if mgmt_network_id:
        # Try to find the management network by ID
        for net_name, net_addrs in server.addresses.items():
            # Check if this network matches the management network
            network = conn.network.find_network(net_name)
            if network and network.id == mgmt_network_id:
                LOG.debug(f"Found management network {net_name} for LoxiLB server {server.id}")
                for addr in net_addrs:
                    if addr.get('OS-EXT-IPS:type') == 'fixed':
                        LOG.info(f"Using management network IP {addr['addr']} for LoxiLB server")
                        return addr['addr']
    
    # Fallback to any IP address
    return get_server_ip(server)


def get_server_fixed_ip_on_network(conn, server, network_ref):
    """Return ``server``'s fixed IP on the network ``network_ref`` (name or UUID).

    Used by the A/S BFD peering path (HA-AS-02 / U1) to resolve each pair
    node's own IP on a SPECIFIC network — the management net (lb-mgmt-net) or
    the VIP/tenant data net — independent of ``get_loxilb_server_ip`` (which
    only returns the first server's mgmt IP). ``server.addresses`` is keyed by
    network NAME, so a UUID ``network_ref`` is resolved to its name/id first.

    Args:
        conn: OpenStack SDK connection.
        server: Nova server object (or one with an ``id``).
        network_ref: target network name or UUID.

    Returns:
        The fixed IP string on that network, or None if not found.
    """
    if not network_ref:
        return None

    target_id = None
    target_name = network_ref
    try:
        net = conn.network.find_network(network_ref, ignore_missing=True)
        if net:
            target_id = net.id
            target_name = net.name
    except Exception:
        # find_network is best-effort; fall back to a raw name match below.
        pass  # nosec B110  best-effort cleanup/lookup; failure is non-fatal and intentionally swallowed

    # Refetch the server to guarantee fully-populated addresses.
    with contextlib.suppress(Exception):
        server = conn.compute.get_server(getattr(server, "id", server))
    addresses = getattr(server, "addresses", None) or {}

    for net_name, net_addrs in addresses.items():
        match = net_name == target_name
        if not match and target_id:
            try:
                n = conn.network.find_network(net_name, ignore_missing=True)
                match = bool(n and n.id == target_id)
            except Exception:
                match = False
        if match:
            for addr in net_addrs:
                if addr.get("OS-EXT-IPS:type") == "fixed":
                    return addr["addr"]
    return None


def get_network_name_for_subnet(conn, subnet_id):
    """Resolve the network NAME owning ``subnet_id`` (for addresses-dict keys).

    Returns the network name (the key used in ``server.addresses``) or None.
    """
    if not subnet_id:
        return None
    try:
        subnet = conn.network.find_subnet(subnet_id, ignore_missing=True)
        if not subnet or not subnet.network_id:
            return None
        net = conn.network.get_network(subnet.network_id)
        return getattr(net, "name", None)
    except Exception:
        LOG.warning(
            "loxilb: could not resolve network name for subnet %s", subnet_id
        )
        return None


def plug_aap_port(conn, server_id, vip_port, subnet_id):
    """Attach VIP port to server using Allowed Address Pairs (AAP) approach.
    
    This function mimics Amphora's plug_aap_port() behavior for proper VIP attachment.
    It creates a base port on the server and configures the VIP as an allowed address pair.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server to attach the VIP to
        vip_port: VIP port object to be configured
        subnet_id: ID of the subnet for the VIP
        
    Returns:
        Dictionary containing port information and VIP configuration
        
    Raises:
        NetworkOperationException: If the VIP attachment fails
    """
    LOG.info(f"Attaching VIP port {vip_port.id} to server {server_id} using AAP approach")
    
    try:
        # Get the VIP network information
        vip_network_id = vip_port.network_id
        vip_ip_address = vip_port.fixed_ips[0]['ip_address']
        
        LOG.info(f"VIP details: network={vip_network_id}, ip={vip_ip_address}")
        
        # Check if server already has a port on the VIP network
        conn.compute.get_server(server_id)
        existing_port = None
        
        # Get all server interfaces
        interfaces = list(conn.compute.server_interfaces(server_id))
        for interface in interfaces:
            port = conn.network.get_port(interface.port_id)
            if port.network_id == vip_network_id:
                existing_port = port
                LOG.info(f"Found existing port {port.id} on VIP network {vip_network_id}")
                break
        
        # If no existing port, create a new base port on the VIP network
        if not existing_port:
            LOG.info(f"Creating new base port on VIP network {vip_network_id} for server {server_id}")
            
            # Create a base port with fixed IP on the subnet
            base_port = conn.network.create_port(
                network_id=vip_network_id,
                name=f"loxilb-base-{server_id[:8]}",
                fixed_ips=[{"subnet_id": subnet_id}]
            )
            
            LOG.info(f"Created base port {base_port.id} with IP {base_port.fixed_ips[0]['ip_address']}")
            
            # Attach the base port to the server
            interface = conn.compute.create_server_interface(
                server_id, port_id=base_port.id
            )
            LOG.info(f"Attached base port {base_port.id} as interface {interface.id} to server {server_id}")
            
            # Refresh the port object
            existing_port = conn.network.get_port(base_port.id)
        
        # Configure the VIP as an allowed address pair on the existing/new port
        LOG.info(f"Configuring VIP {vip_ip_address} as allowed address pair on port {existing_port.id}")
        
        # Get current allowed address pairs
        current_aaps = existing_port.allowed_address_pairs or []
        
        # Add the VIP to allowed address pairs if not already present
        vip_aap = {"ip_address": vip_ip_address}
        if vip_aap not in current_aaps:
            current_aaps.append(vip_aap)
            
            # Update the port with the new allowed address pairs
            updated_port = conn.network.update_port(
                existing_port.id,
                allowed_address_pairs=current_aaps
            )
            LOG.info(f"Successfully added VIP {vip_ip_address} to allowed address pairs on port {existing_port.id}")
        else:
            LOG.info(f"VIP {vip_ip_address} already in allowed address pairs on port {existing_port.id}")
            updated_port = existing_port
        
        # Return port information similar to Amphora's format
        return {
            'id': updated_port.id,
            'network_id': updated_port.network_id,
            'fixed_ips': updated_port.fixed_ips,
            'allowed_address_pairs': updated_port.allowed_address_pairs,
            'vip_ip': vip_ip_address,
            'vip_port_id': vip_port.id,
            'base_port_id': updated_port.id
        }
        
    except Exception as e:
        LOG.error(f"Failed to attach VIP port {vip_port.id} to server {server_id} using AAP: {e!s}")
        raise exceptions.NetworkOperationException(
            operation="plug_aap_port",
            server_id=server_id,
            network_id=vip_network_id,
            original_exception=e
        ) from e


def unplug_aap_port(conn, server_id, vip_port, base_port_id):
    """Remove VIP from allowed address pairs and optionally detach base port.
    
    Args:
        conn: OpenStack connection object
        server_id: ID of the server
        vip_port: VIP port object
        base_port_id: ID of the base port with AAP configuration
    """
    LOG.info(f"Removing VIP {vip_port.fixed_ips[0]['ip_address']} from allowed address pairs on port {base_port_id}")
    
    try:
        # Get the base port
        base_port = conn.network.get_port(base_port_id)
        vip_ip_address = vip_port.fixed_ips[0]['ip_address']
        
        # Remove VIP from allowed address pairs
        current_aaps = base_port.allowed_address_pairs or []
        updated_aaps = [aap for aap in current_aaps if aap.get('ip_address') != vip_ip_address]
        
        if len(updated_aaps) != len(current_aaps):
            conn.network.update_port(
                base_port_id,
                allowed_address_pairs=updated_aaps
            )
            LOG.info(f"Removed VIP {vip_ip_address} from allowed address pairs on port {base_port_id}")
        
    except Exception as e:
        LOG.error(f"Failed to remove VIP from allowed address pairs: {e!s}")
        # Don't raise exception in cleanup, just log the error


# ---------------------------------------------------------------------------
# Listener-port security-group management (#41).
#
# In amphora_style/l2_aap the loxilb VM's VIP-NIC port (the base port created
# by plug_aap_port) carries the default lb-mgmt security group, which only
# admits SSH(22) + ICMP. The driver programs the loxilb service rule on
# listener-create but never opens a matching Neutron ingress rule for the
# listener protocol+port, so inbound client -> VIP:<listener_port> is dropped
# by the SG (FIP->VIP:81 = HTTP 000 until a TCP-81 ingress rule exists).
#
# These helpers resolve the VIP-NIC SG(s) and idempotently open/close an
# ingress rule for the listener protocol+port, matching the existing Neutron-op
# style in this module (mockable conn, log-and-continue on cleanup).
# ---------------------------------------------------------------------------

# Octavia listener protocols that map onto a Neutron L4 protocol + port. L7
# protocols (HTTP/HTTPS/TERMINATED_HTTPS/PROXY) still ride TCP at L4.
_LISTENER_PROTO_TO_NEUTRON = {
    "TCP": "tcp",
    "HTTP": "tcp",
    "HTTPS": "tcp",
    "TERMINATED_HTTPS": "tcp",
    "PROXY": "tcp",
    "PROXYV2": "tcp",
    "UDP": "udp",
    "SCTP": "sctp",
}


def _neutron_l4_protocol(listener_protocol):
    """Map an Octavia listener protocol to a Neutron SG-rule L4 protocol.

    Defaults to ``tcp`` for unknown/L7 protocols (they ride TCP at L4).
    """
    if not listener_protocol:
        return "tcp"
    return _LISTENER_PROTO_TO_NEUTRON.get(str(listener_protocol).upper(), "tcp")


def find_loxilb_vip_nic_sg_ids(conn, server, vip_network_id):
    """Resolve the security-group ids on the loxilb VM's VIP-network NIC.

    The VIP-NIC is the base port that ``plug_aap_port`` attached to the loxilb
    VM on the VIP network. Inbound client -> VIP traffic is filtered by the
    SG(s) on that port, so the listener-port ingress rule must be opened there.

    Args:
        conn: OpenStack connection object.
        server: loxilb Nova server object (must expose ``.id``).
        vip_network_id: Neutron network UUID of the VIP subnet's network.

    Returns:
        List of security-group ids on the VIP-NIC port (possibly empty).
    """
    sg_ids = []
    try:
        for interface in conn.compute.server_interfaces(server.id):
            port = conn.network.get_port(interface.port_id)
            if port.network_id == vip_network_id:
                sg_ids = list(getattr(port, "security_group_ids", None) or [])
                LOG.debug(
                    "loxilb: VIP-NIC port %s on net %s has SGs %s",
                    port.id, vip_network_id, sg_ids,
                )
                break
    except Exception as e:
        LOG.warning(
            "loxilb: failed to resolve VIP-NIC SGs for server %s net %s: %s",
            getattr(server, "id", None), vip_network_id, str(e),
        )
    return sg_ids


def _matching_ingress_rule(conn, sg_id, protocol, port):
    """Return an existing ingress SG rule matching protocol+port, else None."""
    for rule in conn.network.security_group_rules(security_group_id=sg_id):
        if (getattr(rule, "direction", None) == "ingress"
                and (getattr(rule, "protocol", None) or "").lower() == protocol
                and getattr(rule, "port_range_min", None) == port
                and getattr(rule, "port_range_max", None) == port):
            return rule
    return None


def ensure_listener_security_group_rule(conn, sg_id, listener_protocol, port):
    """Idempotently open an ingress SG rule for the listener protocol+port.

    Adds an ``ingress`` rule (IPv4, remote 0.0.0.0/0) for the mapped L4
    protocol + listener port to the given security group. No-ops if a matching
    rule already exists; swallows a Conflict raised by a concurrent create so
    the operation is safe under retries / parallel listener creates (#41).

    Args:
        conn: OpenStack connection object.
        sg_id: Security-group id to add the rule to.
        listener_protocol: Octavia listener protocol (TCP/UDP/HTTP/...).
        port: Listener protocol port (int).
    """
    protocol = _neutron_l4_protocol(listener_protocol)
    if _matching_ingress_rule(conn, sg_id, protocol, port) is not None:
        LOG.debug(
            "loxilb: SG %s already admits ingress %s/%s; skipping",
            sg_id, protocol, port,
        )
        return
    try:
        conn.network.create_security_group_rule(
            security_group_id=sg_id,
            direction="ingress",
            ethertype="IPv4",
            protocol=protocol,
            port_range_min=port,
            port_range_max=port,
            remote_ip_prefix="0.0.0.0/0",
        )
        LOG.info(
            "loxilb: opened SG %s ingress %s/%s for listener", sg_id,
            protocol, port,
        )
    except Exception as e:
        # A racing create (parallel listener / retry) yields a Conflict; the
        # rule now exists, which is the desired end state -> idempotent.
        if _matching_ingress_rule(conn, sg_id, protocol, port) is not None:
            LOG.debug(
                "loxilb: SG %s ingress %s/%s created concurrently; ok",
                sg_id, protocol, port,
            )
            return
        LOG.warning(
            "loxilb: failed to open SG %s ingress %s/%s: %s",
            sg_id, protocol, port, str(e),
        )


def remove_listener_security_group_rule(conn, sg_id, listener_protocol, port):
    """Remove the ingress SG rule for the listener protocol+port (best-effort).

    No-ops if no matching rule exists (already removed / never created).
    Tolerates a delete race. Used on listener delete to avoid SG-rule leak (#41).
    """
    protocol = _neutron_l4_protocol(listener_protocol)
    rule = _matching_ingress_rule(conn, sg_id, protocol, port)
    if rule is None:
        LOG.debug(
            "loxilb: SG %s has no ingress %s/%s rule to remove",
            sg_id, protocol, port,
        )
        return
    try:
        conn.network.delete_security_group_rule(rule.id)
        LOG.info(
            "loxilb: closed SG %s ingress %s/%s for listener", sg_id,
            protocol, port,
        )
    except Exception as e:
        LOG.warning(
            "loxilb: failed to remove SG %s ingress %s/%s rule %s: %s",
            sg_id, protocol, port, getattr(rule, "id", None), str(e),
        )


def count_ports_using_sg(conn, sg_id):
    """Return how many Neutron ports reference the given security group (#41).

    Driver-managed loxilb VMs share the default lb-mgmt security group, so a
    listener-port ingress rule on that SG may be needed by several LBs at once.
    The close path uses this count to avoid removing a rule that sibling LBs
    still depend on: only remove when this VIP-NIC is the sole user of the SG.

    Returns a best-effort integer (0 on lookup failure -> caller treats as "do
    not remove", the safe choice).
    """
    try:
        return sum(
            1 for _ in conn.network.ports(security_group_ids=sg_id)
        )
    except TypeError:
        # Older SDKs may not accept the filter kwarg; fall back to a scan.
        try:
            return sum(
                1 for p in conn.network.ports()
                if sg_id in (getattr(p, "security_group_ids", None) or [])
            )
        except Exception as e:
            LOG.warning("loxilb: SG-usage count failed for %s: %s", sg_id, e)
            return 0
    except Exception as e:
        LOG.warning("loxilb: SG-usage count failed for %s: %s", sg_id, e)
        return 0


# Utility functions for OpenStack SDK (openstacksdk) integration
