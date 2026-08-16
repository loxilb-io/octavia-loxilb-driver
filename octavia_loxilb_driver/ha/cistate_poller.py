"""Per-node LoxiLB cistate poller + role->operating_status mapping (Strand B, HA-02).

FR-HA-01: the LoxiLB cistate endpoint (``GET /config/cistate/all``) is
NODE-LOCAL — every node answers only for itself (MASTER / BACKUP / FAULT /
NOT_DEFINED for its own instances). To know which node actually owns the VIP we
therefore must poll EVERY node and reconcile, NOT round-robin the shared client
(``LoxiLBAPIClient.get()`` picks a non-deterministic node and cannot attribute a
MASTER/BACKUP role to a node).

This module is a pure HELPER (no cotyledon service of its own): 07-04 wires
``poll_cluster_roles`` + ``map_role_to_operating_status`` into HeartbeatService.
Both functions DEGRADE-NEVER-CRASH: a node unreachable or returning forged /
garbage data degrades for that node only and never propagates an exception, and
an ambiguous cluster view (0 or 2+ MASTERs owning the VIP) degrades to OFFLINE
rather than flipping to a confident ONLINE on a single ambiguous poll
(split-brain / role-spoof mitigation, T-07B-01/02/03).
"""


from typing import Any

from octavia_lib.common import constants as lib_consts
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient

LOG = logging.getLogger(__name__)
CONF = cfg.CONF

# Reference (documentary): the cistate state vocabulary fixed by loxilb
# common.go:50-58. Any value outside this set is untrusted external input (V5)
# and is treated as not-MASTER. NOTE: this is NOT used as a runtime allowlist —
# the `state != "MASTER"` check in map_role_to_operating_status already rejects
# every non-MASTER (including garbage) value; gating on membership here would
# add no filtering (see WR-03).
_CI_STATE = {"MASTER", "BACKUP", "FAULT", "NOT_DEFINED"}


def _strip_cidr(vip: Any) -> str:
    """Return the bare address from a CIDR vip (``10.0.0.4/32`` -> ``10.0.0.4``).

    Tolerant of None / non-str / missing suffix (degrade-never-crash); mirrors
    the member-health CIDR strip in strategy/amphora_style.py:419.
    """
    if not vip:
        return ""
    return str(vip).split("/", 1)[0]


def poll_cluster_roles(client: LoxiLBAPIClient) -> dict[str, Any]:
    """Poll EVERY node's cistate and reconcile per-node (FR-HA-01: node-local).

    For each endpoint in ``client.endpoints`` a FRESH single-target probe client
    is built (W3 thread-safety: never mutate the shared client's ``.endpoints``)
    scoped to that one node at construction time (CR-01: ``endpoints_override``
    + reused ``version_adapter`` so no init-time call hits a different node)
    and queried once via ``get_cistate``. A node that is unreachable or returns
    garbage degrades to ``{}`` for that node and NEVER crashes the cycle (mirror
    heartbeat_service per-source isolation).

    Args:
        client: the shared LoxiLBAPIClient (read for ``.endpoints`` + ``.config``
            only; its round-robin ``get()`` is intentionally NOT used).

    Returns:
        ``{endpoint_url: {instance: {state, vip, sync, ...}}}``. The per-node
        dict is ``{}`` when that node was unreachable / returned no Attr.
    """
    roles: dict[str, Any] = {}
    for ep in client.endpoints:
        url = ep["url"]
        try:
            # Fresh per-node probe client targeting ONLY this node — never
            # mutate the shared client (W3); never round-robin (FR-HA-01).
            # CR-01: scope the probe to this single endpoint at CONSTRUCTION
            # time (endpoints_override) and reuse the shared client's
            # already-resolved version adapter so NO init-time network call —
            # including version discovery (GET /version) — ever touches a
            # different node's pool. Without this, __init__ ran
            # _select_version_adapter() against the FULL shared pool before the
            # endpoint was narrowed, breaking per-node isolation and wasting N
            # GET /version calls per cycle.
            probe = LoxiLBAPIClient(
                config=client.config,
                endpoints_override=[url],
                version_adapter=getattr(client, "version_adapter", None),
            )
            roles[url] = {
                entry["instance"]: entry
                for entry in probe.get_cistate()
                if isinstance(entry, dict) and "instance" in entry
            }
        except Exception as exc:
            # Degrade-never-crash; log node url + exc TYPE only (no body/token).
            LOG.warning(
                "loxilb: cistate poll failed node=%s: %s",
                url,
                type(exc).__name__,
            )
            roles[url] = {}
    return roles


def map_role_to_operating_status(
    roles: dict[str, Any],
    vip: str,
    require_vip_ownership: bool = True,
) -> str:
    """Map a reconciled cluster view to an Octavia LB operating_status.

    ONLINE iff EXACTLY ONE instance across all nodes reports ``state == MASTER``
    (and, when ``require_vip_ownership``, that MASTER's cistate ``vip`` matches
    the LB ``vip``). Zero MASTERs (transient mid-failover) or 2+ MASTERs
    (split-brain / a node forging MASTER, T-07B-01) is ambiguous and degrades to
    OFFLINE — we never flip to a confident ONLINE on a single ambiguous poll.
    Unknown / garbage state strings are treated as not-MASTER (V5). This is a
    PURE mapping and NEVER raises (mirror map_endpoint_state_to_member_status).

    ``require_vip_ownership`` (default True) suits an EXTERNAL keepalived/BGP
    LoxiLB cluster, whose cistate ``.vip`` carries the owned VIP. The driver-
    managed amphora_style A/S pair runs NATIVE BFD, where loxilb's
    ``BFDSessionNotify`` hard-codes ``vip=0.0.0.0`` (cluster.go:99) — the VIP is
    owned via the LB rule's externalIP + datapath, NOT the CI ``.vip`` field — so
    that caller passes ``require_vip_ownership=False`` and the signal is purely
    "exactly one MASTER in the pair" (the BFD election result). The split-brain
    defense (2+ MASTERs -> OFFLINE) holds in BOTH modes.

    Args:
        roles: output of :func:`poll_cluster_roles`.
        vip: the LB VIP to check ownership of (CIDR suffix tolerated).
        require_vip_ownership: when True a MASTER counts only if its cistate vip
            matches ``vip``; when False any MASTER counts (native-BFD).

    Returns:
        ``lib_consts.ONLINE`` or ``lib_consts.OFFLINE``.
    """
    want = _strip_cidr(vip)
    master_owners = 0
    try:
        for _url, instances in (roles or {}).items():
            if not isinstance(instances, dict):
                continue
            for entry in instances.values():
                if not isinstance(entry, dict):
                    continue
                state = entry.get("state")
                # Garbage / out-of-vocab state strings are simply not "MASTER"
                # (untrusted external input, V5) — the `!= "MASTER"` check alone
                # rejects them. The split-brain / role-spoof defense is NOT this
                # allowlist; it is the exactly-one-MASTER count check below (2+
                # MASTERs -> OFFLINE, never a confident ONLINE on an ambiguous
                # poll; T-07B-01).
                if state != "MASTER":
                    continue
                if not require_vip_ownership:
                    # Native-BFD: cistate.vip is always 0.0.0.0; one MASTER in
                    # the pair IS the ONLINE signal (VIP ownership is datapath).
                    master_owners += 1
                elif _strip_cidr(entry.get("vip")) == want and want:
                    master_owners += 1
    except Exception as exc:  # absolute degrade guard — never raise
        LOG.warning(
            "loxilb: cistate role mapping degraded: %s", type(exc).__name__
        )
        return str(lib_consts.OFFLINE)

    # Exactly one MASTER -> ONLINE; otherwise degrade.
    if master_owners == 1:
        return str(lib_consts.ONLINE)
    return str(lib_consts.OFFLINE)
