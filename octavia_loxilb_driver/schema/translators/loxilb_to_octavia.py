# octavia_loxilb_driver/schema/translators/loxilb_to_octavia.py

"""Pure function: LoxiLB transport model -> Octavia intent model (reverse direction)."""


from oslo_log import log as logging

from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry import LoadbalanceEntry
from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool

LOG = logging.getLogger(__name__)

# Reverse sel -> algorithm mapping
_SEL_ALGORITHM_MAP = {
    0: "ROUND_ROBIN",
    1: "SOURCE_IP_PORT",
    3: "SOURCE_IP",
    4: "LEAST_CONNECTIONS",
}

# Reverse probetype -> HM type mapping
_PROBETYPE_HM_TYPE_MAP = {
    "http": "HTTP",
    "https": "HTTPS",
    "tcp": "TCP",
    "udp": "UDP_CONNECT",
    "ping": "PING",
    "sctp": "SCTP",
    "none": "TCP",
}


def loxilb_service_to_octavia_lb(
    transport: LoadbalanceEntry, mapping_context: dict
) -> LoadBalancer:
    """Translate a LoxiLB LoadbalanceEntry transport object to an Octavia LoadBalancer intent.

    Pre-condition: validate_loxilb_compatible(intent) was called and did not raise (D-36).
    This function ASSUMES the transport was produced by lb_to_loxilb_service() on a gated intent.

    mapping_context shape (D-40 hybrid pattern):
        {
            service_name: {
                'original_protocol': str,   # Octavia protocol before lossy projection to tcp/udp/sctp
                'octavia_id': str,          # Original Octavia LB UUID
                'project_id': str,          # Project owning the LB
                'vip': str,                 # VIP IP address
                'port': int,                # Listener protocol_port
                'admin_state_up': bool,     # LB admin_state_up (not stored in LoxiLB)
            }
        }

    The controller-worker builds this via ResourceMappingStore.fetch_mapping_context([service_name])
    BEFORE calling this function. Translator does no I/O.

    If mapping_context lacks the expected service_name key, raises KeyError with the missing key name
    (NOT a custom exception — the controller-worker is responsible for populating the context;
    a missing key is a programmer error, not an Octavia-facing condition).
    """
    svc_args = transport.service_arguments
    service_name = svc_args.name

    # Retrieve context — KeyError on missing key is intentional (programmer error, not Octavia error)
    if service_name not in mapping_context:
        raise KeyError(
            f"mapping_context is missing key '{service_name}'. "
            "The controller-worker must call ResourceMappingStore.fetch_mapping_context() "
            "before invoking loxilb_service_to_octavia_lb()."
        )

    ctx = mapping_context[service_name]
    original_protocol = ctx["original_protocol"]
    octavia_id = ctx["octavia_id"]
    project_id = ctx["project_id"]
    vip = ctx["vip"]
    port = ctx["port"]
    admin_state_up = ctx.get("admin_state_up", True)

    LOG.debug(
        "loxilb:translate reverse service_name=%s octavia_id=%s original_protocol=%s",
        service_name,
        octavia_id,
        original_protocol,
    )

    # Reverse algorithm sel -> lb_algorithm
    sel_value = svc_args.sel.value if svc_args.sel else 0
    lb_algorithm = _SEL_ALGORITHM_MAP.get(sel_value, "ROUND_ROBIN")

    # Recover HM from probe fields
    healthmonitor: HealthMonitor | None = None
    if svc_args.monitor and svc_args.probetype:
        probetype_str = svc_args.probetype.value
        hm_type = _PROBETYPE_HM_TYPE_MAP.get(probetype_str, "TCP")
        probe_retries = svc_args.probe_retries if svc_args.probe_retries else 3
        probe_timeout = svc_args.probe_timeout if svc_args.probe_timeout else 3

        # Parse probereq back into http_method + url_path if set
        http_method: str | None = None
        url_path: str | None = None
        probereq = svc_args.probereq
        if probereq and " " in probereq:
            parts = probereq.split(" ", 1)
            http_method = parts[0]
            url_path = parts[1]

        expected_codes = "200"
        if svc_args.proberesp:
            expected_codes = svc_args.proberesp

        healthmonitor = HealthMonitor(
            id=f"{octavia_id}-hm",
            project_id=project_id,
            pool_id=f"{octavia_id}-pool",
            # hm_type / http_method are recovered from LoxiLB probe fields via
            # lookup maps whose values are valid Octavia vocab, but mypy cannot
            # prove the runtime str matches the model's Literal[...] union.
            type=hm_type,  # type: ignore[arg-type]  # mapped to valid HM-type vocab
            delay=5,
            timeout=probe_timeout,
            max_retries=probe_retries,
            expected_codes=expected_codes,
            http_method=http_method,  # type: ignore[arg-type]  # parsed HTTP method vocab
            url_path=url_path,
        )

    # Recover members from endpoints
    members: list[Member] = []
    for i, ep in enumerate(transport.endpoints):
        member = Member(
            id=f"{octavia_id}-member-{i}",
            project_id=project_id,
            pool_id=f"{octavia_id}-pool",
            # octavia-lib's Member type-hints address as IP*Address but the data
            # model accepts (and stores) the plain str form at runtime.
            address=ep.endpoint_ip,  # type: ignore[arg-type]  # str IP accepted at runtime
            protocol_port=ep.target_port,
            weight=ep.weight,
        )
        members.append(member)

    # Recover pool — use original_protocol for pool protocol (recovers HTTP from tcp lossy projection)
    # Pool protocol is mapped from original_protocol (PATTERNS §4 — canonical recovery)
    pool_protocol = original_protocol if original_protocol in (
        "TCP", "UDP", "HTTP", "HTTPS", "PROXY", "PROXYV2"
    ) else "TCP"

    pool = Pool(
        id=f"{octavia_id}-pool",
        project_id=project_id,
        protocol=pool_protocol,  # type: ignore[arg-type]
        lb_algorithm=lb_algorithm,  # type: ignore[arg-type]
        members=members,
        healthmonitor=healthmonitor,
    )

    # Recover listener — use original_protocol (MAP-03 column's payoff: recovers HTTPS from tcp)
    listener_protocol = original_protocol if original_protocol in (
        "TCP", "UDP", "HTTP", "HTTPS", "TERMINATED_HTTPS", "PROXY", "PROXYV2"
    ) else "TCP"

    listener = Listener(
        id=f"{octavia_id}-listener",
        project_id=project_id,
        protocol=listener_protocol,  # type: ignore[arg-type]
        protocol_port=port,
        default_pool=pool,
    )

    return LoadBalancer(
        id=octavia_id,
        project_id=project_id,
        vip_address=vip,
        admin_state_up=admin_state_up,
        listeners=[listener],
    )
