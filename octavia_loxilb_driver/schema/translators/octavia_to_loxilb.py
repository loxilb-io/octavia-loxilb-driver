# octavia_loxilb_driver/schema/translators/octavia_to_loxilb.py

"""Pure functions: Octavia intent models -> LoxiLB transport models."""


from typing import Any

from oslo_log import log as logging

from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry import LoadbalanceEntry
from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry_endpoints_item import (
    LoadbalanceEntryEndpointsItem,
)
from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry_service_arguments import (
    LoadbalanceEntryServiceArguments,
)
from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry_service_arguments_probetype import (
    LoadbalanceEntryServiceArgumentsProbetype,
)
from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry_service_arguments_protocol import (
    LoadbalanceEntryServiceArgumentsProtocol,
)
from octavia_loxilb_driver._loxilb_api.models.loadbalance_entry_service_arguments_sel import (
    LoadbalanceEntryServiceArgumentsSel,
)
from octavia_loxilb_driver.common import constants as loxilb_constants
from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member

LOG = logging.getLogger(__name__)

# Protocol collapse table — verbatim from resource_mapping/mapper.py::_map_protocol
# (PATTERNS §4 — canonical lossy projection; MAP-03's original_protocol column recovers it)
_PROTOCOL_MAP = {
    "HTTP": "tcp",
    "HTTPS": "tcp",
    "TERMINATED_HTTPS": "tcp",
    "TCP": "tcp",
    "UDP": "udp",
    "SCTP": "sctp",
    "PROXY": "tcp",
    "PROXYV2": "tcp",
}

# LoxiLB algorithm selector values (0=rr, 1=hash, 2=wrr, 3=persist/src_ip, 4=lc)
_ALGORITHM_SEL_MAP = {
    "ROUND_ROBIN": LoadbalanceEntryServiceArgumentsSel.VALUE_0,
    "SOURCE_IP_PORT": LoadbalanceEntryServiceArgumentsSel.VALUE_1,
    "SOURCE_IP": LoadbalanceEntryServiceArgumentsSel.VALUE_3,
    "LEAST_CONNECTIONS": LoadbalanceEntryServiceArgumentsSel.VALUE_4,
}

# Map Octavia HM type -> LoxiLB probetype
_HM_TYPE_PROBETYPE_MAP = {
    "HTTP": LoadbalanceEntryServiceArgumentsProbetype.HTTP,
    "HTTPS": LoadbalanceEntryServiceArgumentsProbetype.HTTPS,
    "TCP": LoadbalanceEntryServiceArgumentsProbetype.TCP,
    "UDP_CONNECT": LoadbalanceEntryServiceArgumentsProbetype.UDP,
    "PING": LoadbalanceEntryServiceArgumentsProbetype.PING,
    "TLS-HELLO": LoadbalanceEntryServiceArgumentsProbetype.HTTPS,
    "SCTP": LoadbalanceEntryServiceArgumentsProbetype.SCTP,
}

# Map LoxiLB protocol string -> transport enum
_LOXILB_PROTOCOL_ENUM_MAP = {
    "tcp": LoadbalanceEntryServiceArgumentsProtocol.TCP,
    "udp": LoadbalanceEntryServiceArgumentsProtocol.UDP,
    "sctp": LoadbalanceEntryServiceArgumentsProtocol.SCTP,
}


def _map_protocol(octavia_protocol: str) -> LoadbalanceEntryServiceArgumentsProtocol:
    """Map Octavia protocol string to LoxiLB transport enum (lossy — collapses HTTP/HTTPS/etc to tcp)."""
    loxilb_str = _PROTOCOL_MAP.get(octavia_protocol.upper(), "tcp")
    return _LOXILB_PROTOCOL_ENUM_MAP.get(loxilb_str, LoadbalanceEntryServiceArgumentsProtocol.TCP)


def _enabled_member_weights(pool: Any) -> list[int]:
    """Collect the weights of a pool's ENABLED members (dict/ORM dual-shape).

    UPTAKE-03 / D-03 + T-08-03: weight uniformity for the WRR (LbSelPrio) decision
    is computed over enabled members ONLY, reusing the enabled-skip idiom from
    ``_pool_members_to_endpoint_dicts`` (``enabled`` falling back to
    ``admin_state_up``, default True). A disabled outlier weight must not silently
    force ``sel=2`` / mis-distribute traffic. Returns ``[]`` when no pool/members.
    """
    if pool is None:
        return []
    members = _get_field(pool, "members", None) or []
    weights: list[int] = []
    for m in members:
        enabled = _get_field(m, "enabled", None)
        if enabled is None:
            enabled = _get_field(m, "admin_state_up", True)
        if not enabled:  # WR-03: catch False AND integer 0 (pre-coercion ORM)
            continue
        weight = _get_field(m, "weight", 1)
        weights.append(int(weight) if weight is not None else 1)
    return weights


def _rr_sel_for_weights(weights: list[int]) -> int:
    """Decide the LoxiLB ``sel`` for a ROUND_ROBIN pool given enabled weights.

    UPTAKE-03 / D-03: plain ``rr`` (sel=0, LbSelRr) IGNORES per-endpoint weights
    in the LoxiLB eBPF datapath (loxilb-io/loxilb-ebpf ->
    kernel/llb_kern_natlbfwd.c). Weight is honored ONLY under ``LbSelPrio``
    (sel=2), where the control plane replicates each endpoint proportional to
    its weight (loxilb-io/loxilb -> pkg/loxinet/rules.go). Therefore
    non-uniform enabled weights MUST map to ``LB_ALGORITHM_PRIORITY`` (the wired
    constant, not a literal); uniform weights stay sel=0 (cheaper datapath, no
    behavior change).
    """
    if len(set(weights)) > 1:
        return loxilb_constants.LB_ALGORITHM_PRIORITY
    return loxilb_constants.LB_ALGORITHM_ROUND_ROBIN


def _map_algorithm(
    octavia_algorithm: str, pool: Any = None
) -> LoadbalanceEntryServiceArgumentsSel:
    """Map Octavia lb_algorithm to LoxiLB sel integer.

    UPTAKE-03 / D-03: when ``pool`` is supplied and the algorithm is ROUND_ROBIN
    with non-uniform ENABLED member weights, this returns the LbSelPrio (sel=2)
    enum so LoxiLB applies weighted round-robin. Uniform-weight RR (and any other
    algorithm) keep their base mapping.
    """
    if octavia_algorithm == "ROUND_ROBIN" and pool is not None:
        sel_int = _rr_sel_for_weights(_enabled_member_weights(pool))
        if sel_int == loxilb_constants.LB_ALGORITHM_PRIORITY:
            return LoadbalanceEntryServiceArgumentsSel.VALUE_2
    return _ALGORITHM_SEL_MAP.get(octavia_algorithm, LoadbalanceEntryServiceArgumentsSel.VALUE_0)


def _member_to_endpoint(member: Member) -> LoadbalanceEntryEndpointsItem:
    """Convert a single Octavia Member intent to a LoxiLB endpoint transport object.

    Pre-condition: validate_loxilb_compatible(intent) was called and did not raise.
    This function ASSUMES a gated intent (D-36: translators do not re-validate).
    """
    return LoadbalanceEntryEndpointsItem(
        endpoint_ip=str(member.address),
        weight=member.weight,
        target_port=member.protocol_port,
    )


def _hm_to_probe_kwargs(
    hm: HealthMonitor, member_port: int
) -> dict:
    """Derive probe-related ServiceArguments fields from an Octavia HealthMonitor.

    Returns a dict of kwargs to pass to LoadbalanceEntryServiceArguments.
    Pre-condition: validate_loxilb_compatible(intent) was called and did not raise.
    This function ASSUMES a gated intent (D-36: translators do not re-validate).
    """
    probetype = _HM_TYPE_PROBETYPE_MAP.get(hm.type, LoadbalanceEntryServiceArgumentsProbetype.TCP)
    kwargs: dict = {
        "monitor": True,
        "probetype": probetype,
        "probeport": member_port,
        # UPTAKE-02 / D-05: LoxiLB probeRetries == inActTryThr == consecutive
        # failed probes before an endpoint goes DOWN == Octavia max_retries_down.
        # max_retries (the up-count) has no LoxiLB equivalent and must NOT drive
        # this knob; both probe paths source max_retries_down (must not disagree).
        "probe_retries": hm.max_retries_down,
        "probe_timeout": hm.timeout,
    }
    # HTTP/HTTPS: set probereq and proberesp if available
    if hm.http_method and hm.url_path:
        kwargs["probereq"] = f"{hm.http_method} {hm.url_path}"
        kwargs["proberesp"] = hm.expected_codes
    return kwargs


def lb_to_loxilb_service(intent: LoadBalancer) -> LoadbalanceEntry:
    """Translate a gated Octavia LoadBalancer intent into a LoxiLB LoadbalanceEntry transport object.

    Pre-condition: validate_loxilb_compatible(intent) was called and did not raise.
    This function ASSUMES a gated intent (D-36: translators do not re-validate).

    The translation uses the first listener's first pool as the primary service definition.
    LoxiLB conflates LB + listener + pool into a single composite service entry.

    Returns a LoadbalanceEntry attrs-model. Use `entry.to_dict()` to get the wire-format dict
    for comparison against fixture JSON (which stores the to_dict() output format).
    """
    LOG.debug("loxilb:translate forward lb_id=%s", intent.id)

    # Extract primary listener (LoxiLB v1: single listener per LB in the composite model)
    listener: Listener | None = intent.listeners[0] if intent.listeners else None

    # Determine protocol from listener (fallback to TCP)
    octavia_protocol = listener.protocol if listener else "TCP"
    loxilb_protocol = _map_protocol(octavia_protocol)

    # Determine port from listener (fallback to 80)
    port = listener.protocol_port if listener else 80

    # Determine algorithm and endpoints from the pool
    sel = LoadbalanceEntryServiceArgumentsSel.VALUE_0  # ROUND_ROBIN default
    endpoints: list[LoadbalanceEntryEndpointsItem] = []
    probe_kwargs: dict = {}

    if listener and listener.default_pool:
        pool = listener.default_pool
        # UPTAKE-03 / D-03: pass the pool so ROUND_ROBIN + non-uniform enabled
        # member weights selects LbSelPrio (sel=2, weighted-RR) instead of rr.
        sel = _map_algorithm(pool.lb_algorithm, pool)

        # Endpoints from pool members
        for member in pool.members:
            endpoints.append(_member_to_endpoint(member))

        # Probe config from health monitor (using first member's port as probeport)
        member_port = pool.members[0].protocol_port if pool.members else port
        if pool.healthmonitor:
            probe_kwargs = _hm_to_probe_kwargs(pool.healthmonitor, member_port)

    # Build ServiceArguments
    svc_args = LoadbalanceEntryServiceArguments(
        external_ip=str(intent.vip_address),
        port=port,
        protocol=loxilb_protocol,
        sel=sel,
        name=intent.id,
        **probe_kwargs,
    )

    return LoadbalanceEntry(
        service_arguments=svc_args,
        endpoints=endpoints,
    )


def _get_field(obj, key, default=None):
    """Extract a field from a dict or an ORM/object input (sub-driver dual-shape)."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# Dict-native algorithm -> LoxiLB sel integer. Mirrors the enum values in
# _ALGORITHM_SEL_MAP (VALUE_0/1/3/4) but emits a plain int for the wire dict.
_ALGORITHM_SEL_INT_MAP = {
    "ROUND_ROBIN": 0,
    "SOURCE_IP_PORT": 1,
    "SOURCE_IP": 3,
    "LEAST_CONNECTIONS": 4,
}

# #36(III): [loxilb] nat_mode (string) -> LoxiLB serviceArguments.mode int.
# LoxiLB modes: 0=DNAT(default), 1=onearm, 2=fullnat, 3=dsr, 4=fullproxy.
# Plain DNAT leaves the return path asymmetric (backend replies straight to the
# client, bypassing loxilb) -> the connection stalls in sync-sent and no traffic
# flows. SNAT/FULLNAT make loxilb source-NAT so the return is symmetric;
# ONEARM is the same-subnet one-arm variant. Both fullnat and onearm were
# live-verified to pass traffic; SNAT maps to fullnat (loxilb has no pure-SNAT
# LB mode).
_NAT_MODE_INT_MAP = {
    "DNAT": 0,
    "ONEARM": 1,
    "FULLNAT": 2,
    "SNAT": 2,
}

# #36 cross-subnet: LoxiLB onearm mode int. Forced for vip_mode=l2_aap so the
# cross-subnet return path is symmetric (loxilb SNATs to its egress/member-NIC
# IP, same subnet as the backend, instead of the VIP).
_LOXILB_MODE_ONEARM = 1


def nat_mode_to_loxilb_int(nat_mode):
    """Map the [loxilb] nat_mode config string to LoxiLB serviceArguments.mode.

    Returns None when nat_mode is None (caller omits 'mode', preserving the
    loxilb default). Unknown values fall back to fullnat (2), the safe
    symmetric-return choice.
    """
    if nat_mode is None:
        return None
    return _NAT_MODE_INT_MAP.get(str(nat_mode).upper(), 2)


def _resolve_pool_from_dict(loadbalancer, listener, pool=None):
    """Best-effort resolve the primary pool (dict/ORM dual-shape).

    Order: explicit ``pool`` arg -> ``listener.default_pool`` ->
    ``loadbalancer.pools[0]``. Returns None when no pool is reachable (e.g. the
    listener-create path, before any pool/members exist — correctly yields an
    empty endpoint list).
    """
    if pool is not None:
        return pool
    dp = _get_field(listener, "default_pool", None)
    if dp is not None:
        return dp
    pools = _get_field(loadbalancer, "pools", None)
    if pools:
        try:
            return pools[0]
        except (IndexError, TypeError, KeyError):
            return None
    return None


def _hm_endpoint_probe_fields(hm, member, target_port):
    """#42: derive per-endpoint LoxiLB probe fields from a pool healthmonitor.

    LoxiLB's per-endpoint liveness (POST /config/endpoint, the EndPoint schema)
    drives member operating_status: an endpoint whose probe fails goes ``nok``
    and LoxiLB stops forwarding to it (``syncEPHostState2Rule`` -> noService).
    The single service-level probeport cannot express a per-member monitor_port
    (e.g. the octavia-tempest member2 monitor_port=9999), so the probe MUST be
    attached per-endpoint.

    Returns a dict of LoxiLB EndPoint probe field names (``probeType`` /
    ``probePort`` / ``probeReq`` / ``probeResp``) to merge into the endpoint
    wire dict. ``probePort`` honors ``member.monitor_port`` when set, else the
    member's data port. Returns ``{}`` when ``hm`` is None.

    HM type -> probe type uses the #35 underscore-canonical
    ENDPOINT_PROBE_TYPE_MAP so UDP_CONNECT (both hyphen + underscore spellings)
    resolves to ``udp`` rather than silently degrading to ``tcp``.
    """
    if hm is None:
        return {}
    hm_type = _get_field(hm, "type", None)
    probe_type = loxilb_constants.ENDPOINT_PROBE_TYPE_MAP.get(hm_type, "tcp")
    monitor_port = _get_field(member, "monitor_port", None)
    probe_port = monitor_port if monitor_port else target_port
    fields: dict = {
        "probeType": probe_type,
        "probePort": int(probe_port),
    }
    if probe_type in ("http", "https"):
        http_method = _get_field(hm, "http_method", "GET") or "GET"
        url_path = _get_field(hm, "url_path", "/") or "/"
        fields["probeReq"] = f"{http_method} {url_path}"
        expected = _get_field(hm, "expected_codes", "200")
        if expected is not None:
            fields["probeResp"] = str(expected)
    return fields


def _pool_members_to_endpoint_dicts(pool, exclude_member_id=None):
    """Enumerate a pool's members into LoxiLB endpoint wire dicts.

    #36: the dict-native adapter previously hardcoded ``endpoints=[]`` so loxilb
    was never programmed with backends and no traffic flowed despite the LB
    reaching ACTIVE. Mirrors ``_member_to_endpoint`` (the Pydantic path) but
    emits plain wire dicts (``endpointIP``/``targetPort``/``weight``) consumed
    by ``api_client.create_loadbalancer()``. Dict/ORM dual-shape.

    #42: when the pool carries a ``healthmonitor`` each endpoint additionally
    gets per-endpoint probe fields (``probeType``/``probePort``/...) so LoxiLB
    health-checks each backend and honors a per-member ``monitor_port``.

    ``exclude_member_id`` drops the member being removed (member-delete recompute,
    where the pool snapshot may still carry it). Administratively-disabled
    members are skipped.
    """
    endpoints: list[dict] = []
    if pool is None:
        return endpoints
    hm = _get_field(pool, "healthmonitor", None)
    members = _get_field(pool, "members", None) or []
    for m in members:
        if exclude_member_id and _get_field(m, "id", None) == exclude_member_id:
            continue
        enabled = _get_field(m, "enabled", None)
        if enabled is None:
            enabled = _get_field(m, "admin_state_up", True)
        if not enabled:  # WR-03: catch False AND integer 0 (pre-coercion ORM)
            continue
        address = _get_field(m, "ip_address", None) or _get_field(m, "address", None)
        port = _get_field(m, "protocol_port", None)
        if not address or port is None:
            continue
        weight = _get_field(m, "weight", 1)
        endpoint = {
            "endpointIP": str(address),
            "targetPort": int(port),
            "weight": int(weight) if weight is not None else 1,
        }
        # #42: attach per-endpoint probe fields when the pool has an HM.
        endpoint.update(_hm_endpoint_probe_fields(hm, m, int(port)))
        endpoints.append(endpoint)
    return endpoints


def _resolve_service_mode(nat_mode, vip_mode):
    """Resolve the LoxiLB serviceArguments.mode int (or None to omit).

    #36 cross-subnet: under ``vip_mode == 'l2_aap'`` the VIP and members may
    live on separate, router-joined subnets (the octavia-tempest topology).
    FULLNAT (mode 2) source-NATs toward the backend using the VIP as the SNAT
    source; cross-subnet, the backend's SYN-ACK to the VIP is routed to the
    VIP-subnet gateway and never returns through the Neutron router to loxilb,
    so the handshake stalls. ONEARM (mode 1) SNATs to loxilb's egress
    (member-subnet) NIC IP — same subnet as the backend — so the reply returns
    at L2 and traffic flows end-to-end (FIP path included). This is also correct
    for the same-subnet l2_aap case (SNAT to the member-NIC IP works there too).

    Therefore l2_aap ALWAYS forces onearm, regardless of the operator's
    ``[loxilb] nat_mode``. When that override changes an EXPLICIT, non-ONEARM
    operator nat_mode, a WARNING is logged (the operator's choice is honoured
    everywhere except this return-path-correctness constraint). ``bgp`` (and an
    unspecified vip_mode) keep honouring the operator nat_mode exactly.

    Returns an int mode, or None to omit the field (preserving the loxilb
    default) — matching the prior nat_mode-only behaviour for non-l2_aap.
    """
    if vip_mode == "l2_aap":
        operator_mode = nat_mode_to_loxilb_int(nat_mode)
        if operator_mode is not None and operator_mode != _LOXILB_MODE_ONEARM:
            # Operator explicitly set a non-ONEARM nat_mode; do NOT silently
            # override — surface why onearm is being forced.
            LOG.warning(
                "loxilb:vip_mode=l2_aap forces NAT mode onearm (mode=1) for "
                "cross-subnet return-path correctness, overriding the "
                "configured [loxilb] nat_mode=%s (mode=%s). The VIP and members "
                "may live on separate router-joined subnets; fullnat/dnat would "
                "source the backend connection from the VIP and the SYN-ACK "
                "would never return to loxilb. Set nat_mode=ONEARM to silence "
                "this warning.",
                nat_mode,
                operator_mode,
            )
        return _LOXILB_MODE_ONEARM
    # bgp or unspecified vip_mode: honour the operator nat_mode as-is.
    return nat_mode_to_loxilb_int(nat_mode)


def lb_to_loxilb_service_from_dict(
    loadbalancer: Any,
    listener: Any,
    pool: Any = None,
    exclude_member_id: str | None = None,
    nat_mode: str | None = None,
    vip_mode: str | None = None,
) -> dict:
    """Dict-native adapter for sub-driver call sites.

    Unlike ``lb_to_loxilb_service`` (which takes a pre-built, gated Pydantic
    ``LoadBalancer`` intent), this adapter accepts plain dicts or ORM objects
    as received by the sub-drivers (e.g. ``LoadBalancerDriver.create``) and
    returns the plain wire-format dict (``{"serviceArguments", "endpoints"}``)
    that ``api_client.create_loadbalancer()`` expects.

    It does NOT call ``LoadBalancer.model_validate()`` — doing so would trip
    Pydantic strict/extra validation on ORM objects carrying extra attributes.
    Instead it extracts the needed fields directly and reuses ``_map_protocol``
    to perform the canonical lossy protocol collapse, emitting the protocol as
    a plain string (``.value``) — never an enum object — to match the dict
    contract the old resource_mapper path produced.

    Args:
        loadbalancer: dict or ORM object with ``id``, optional ``project_id``,
            and a VIP exposed as ``vip.ip_address`` / ``vip_address`` / ``vip``.
        listener: dict or ORM object with ``protocol`` and ``protocol_port``.
        nat_mode: the operator-configured ``[loxilb] nat_mode`` string (or None).
        vip_mode: the effective per-LB vip_mode (``'l2_aap'`` / ``'bgp'`` / None).
            #36: ``'l2_aap'`` FORCES onearm (mode=1) regardless of nat_mode for
            cross-subnet return-path correctness; ``'bgp'`` / None honour
            nat_mode.

    Returns:
        A mutable wire-format dict. ``serviceArguments.name`` defaults to the
        LB id for traceability; callers (loadbalancer_driver.create) overwrite
        it with the D-05 service name after the call.
    """
    lb_id = _get_field(loadbalancer, "id", "") or ""

    # VIP resolution: nested vip.ip_address -> vip_address -> vip-as-string.
    vip = _get_field(loadbalancer, "vip", None)
    vip_ip = _get_field(vip, "ip_address", None) if vip is not None else None
    if not vip_ip:
        vip_ip = _get_field(loadbalancer, "vip_address", None)
    if not vip_ip and isinstance(vip, str):
        vip_ip = vip

    l_protocol = _get_field(listener, "protocol", "TCP") or "TCP"
    l_port = _get_field(listener, "protocol_port", 80)

    # CR-05: fail cleanly instead of emitting a malformed wire dict. The old
    # resource_mapper path raised LoxiLBMappingException when the VIP was
    # unresolved; the dict-native adapter must not silently degrade to
    # externalIP=None (callers build a service key / call create_loadbalancer
    # with a null VIP) nor TypeError on int(None) when the port is missing.
    if not vip_ip:
        raise exceptions.LoxiLBMappingException(
            "Cannot translate LB to LoxiLB service: VIP address unresolved",
            resource_type="loadbalancer",
            resource_id=lb_id or None,
            mapping_direction="octavia_to_loxilb",
        )
    if l_port is None:
        raise exceptions.LoxiLBMappingException(
            "Cannot translate LB to LoxiLB service: listener protocol_port "
            "is required",
            resource_type="listener",
            resource_id=lb_id or None,
            mapping_direction="octavia_to_loxilb",
        )

    # #36: resolve the pool and enumerate its members into LoxiLB endpoints.
    # Without this the rule is pushed endpoint-less and loxilb forwards nothing.
    # When no pool is reachable (e.g. the listener-create path before members
    # exist) this yields sel=ROUND_ROBIN + endpoints=[] — the prior behaviour.
    resolved_pool = _resolve_pool_from_dict(loadbalancer, listener, pool)
    sel = 0  # ROUND_ROBIN default
    if resolved_pool is not None:
        algo = _get_field(resolved_pool, "lb_algorithm", None) or _get_field(
            resolved_pool, "algorithm", None
        )
        if algo:
            sel = _ALGORITHM_SEL_INT_MAP.get(algo, 0)
            # UPTAKE-03 / D-03: ROUND_ROBIN with non-uniform ENABLED member
            # weights must map to LbSelPrio (sel=2) — plain rr (sel=0) ignores
            # weights in the LoxiLB datapath (loxilb-io/loxilb-ebpf ->
            # kernel/llb_kern_natlbfwd.c); weight is honored only under
            # LbSelPrio (loxilb-io/loxilb -> pkg/loxinet/rules.go).
            # Uniform-weight RR stays sel=0. Wire the constant, never a literal 2.
            if algo == "ROUND_ROBIN":
                sel = _rr_sel_for_weights(_enabled_member_weights(resolved_pool))
    endpoints = _pool_members_to_endpoint_dicts(
        resolved_pool, exclude_member_id=exclude_member_id
    )

    svc_args = {
        "externalIP": str(vip_ip),
        "port": int(l_port),
        "protocol": _map_protocol(l_protocol).value,
        "sel": sel,
        "name": lb_id,  # traceability; caller overrides with D-05 name
    }

    # #36(III) + cross-subnet: set the LoxiLB NAT mode so the return path is
    # symmetric. vip_mode=l2_aap FORCES onearm (mode=1) for cross-subnet
    # correctness (warning logged on explicit-nat_mode override); bgp/None
    # honour the operator nat_mode.
    mode_int = _resolve_service_mode(nat_mode, vip_mode)
    if mode_int is not None:
        svc_args["mode"] = mode_int

    # VIP-01/D-01/D-04: vip_mode=bgp -> LoxiLB advertises the VIP via BGP. Set on
    # EVERY sub-driver POST path (member/pool/listener/lb) from this single
    # translator source so the flag can never diverge from `mode`/vip_mode again.
    svc_args["bgp"] = vip_mode == "bgp"

    return {"serviceArguments": svc_args, "endpoints": endpoints}
