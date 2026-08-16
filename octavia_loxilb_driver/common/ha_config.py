"""LoxiLB HA per-node cloud-init / user_data template builders.

Pure-function templating (no I/O) for the two driver-managed ACTIVE_STANDBY
HA modes, selected by ``[loxilb] ha_mode`` (D-03):

  * ``bfd`` (default, D-04): native in-process BFD via the loxilb launch flags
    ``--cluster=<peer> --self=<idx> --ka=<peer>:<self>``. Setting ``--cluster``
    co-enables xSync conntrack sync (``clusterMode=true`` iff ``--cluster`` set —
    loxilb-io/loxilb -> pkg/loxinet/loxinet.go) and sidesteps the
    keepalived-sidecar path implicated in LoxiLB Defect #6.
  * ``keepalived`` (alternative, D-05): keepalived.conf (VRRP) + notify.sh that
    POSTs role to ``/config/cistate``. keepalived ALONE does NOT engage xSync,
    so this builder MUST ALSO emit the loxilb ``--cluster``/``--self`` drop-in
    (no ``--ka``) so conntrack sync still engages.

Value shapes verified against the upstream LoxiLB CICD source. NOTE: this repo
vendors ONLY the API spec (3rdparty/loxilb/api/swagger.yml); the files below are
NOT present locally and must be read in the upstream repository:
  * loxilb-io/loxilb -> cicd/common.sh -> get_llb_peerIP()
    (the --cluster=<peer> --self=<idx> / --ka=<peer>:<self> flag shapes)
  * loxilb-io/loxilb -> cicd/ha1/keepalived_config/{keepalived.conf,notify.sh}

Injection mechanism A (Pitfall 1): the loxilb in-guest unit's ExecStart is
overridden by a systemd drop-in written by cloud-init, then
``systemctl daemon-reload && systemctl restart loxilb`` relaunches loxilb with
the HA flags. Per 09-SPIKE.md, the BFD readiness signal the driver polls is
``GET /config/bfd/all`` ``state == "BFDUp"`` (NOT the cistate ``.sync`` integer,
which is null when idle).

Security: keepalived ``auth_pass`` is ALWAYS a caller-supplied secret arg
(sourced from a ``secret=True`` opt in 09-03), NEVER the insecure ``cicd/ha1``
sample literal (threat T-09-01); user_data bodies are never logged.
"""

from oslo_log import log as logging

LOG = logging.getLogger(__name__)

# BFD interval/retry module defaults (µs / count) — observed live on c5.metal
# (09-SPIKE.md "cistate sync semantics"): interval 100000 µs = 100 ms, retry 3
# (LoxiLB's own --ka defaults). 09-03 sources the config-opt defaults from here.
DEFAULT_BFD_INTERVAL = 100000
DEFAULT_BFD_RETRY = 3

# loxilb systemd drop-in path (mechanism A, Pitfall 1).
_LOXILB_DROPIN_PATH = "/etc/systemd/system/loxilb.service.d/ha.conf"

# Where the keepalived notify hook is written in-guest (mirrors cicd/ha1 layout).
_NOTIFY_PATH = "/etc/keepalived/notify.sh"
_KEEPALIVED_CONF_PATH = "/etc/keepalived/keepalived.conf"

# loxilb in-guest REST endpoint the keepalived notify hook POSTs role changes to.
_CISTATE_URL = "http://0.0.0.0:11111/netlox/v1/config/cistate"


def _validate_idx(idx):
    """Constrain the node index to {0, 1} (T-09-02: driver-controlled input)."""
    if idx not in (0, 1):
        raise ValueError(
            f"loxilb: ha_config idx must be 0 or 1 (got {idx!r})"
        )


def _bfd_dropin_block(idx, peer_ip, self_ip, ka_suffix=""):
    """Render the systemd drop-in that appends the cluster/self(/ka) flags.

    Mechanism A: overrides ExecStart by clearing it (empty ``ExecStart=``) then
    re-launching loxilb with the HA flags appended. ``ka_suffix`` carries the
    ``--ka=...`` token for the BFD path and is empty for the keepalived path
    (D-05: --cluster/--self only, no --ka).

    CR-01: when ``peer_ip`` is unknown at boot (the chicken-and-egg pre-boot
    case — the peer VM does not exist yet), emit ONLY ``--self=idx`` (a valid
    standalone boot) instead of a broken ``--cluster=None``/``--ka=None:None``
    that loxilb cannot parse. The peering is then established post-boot by the
    U1/09-06 injection mechanism + the 09-05 BFDUp auto-heal reconcile. ``idx``
    is always load-bearing and always emitted.
    """
    if peer_ip is None:
        # No peer known yet -> standalone --self only (CR-01). No --cluster, no
        # --ka (a None ka_suffix would be meaningless). xSync engages once the
        # peer is configured post-boot (U1/09-06).
        exec_flags = f"--self={idx}"
    else:
        exec_flags = f"--cluster={peer_ip} --self={idx}{ka_suffix}"
    return (
        f"  - path: {_LOXILB_DROPIN_PATH}\n"
        "    content: |\n"
        "      [Service]\n"
        "      ExecStart=\n"
        f"      ExecStart=/usr/local/sbin/loxilb {exec_flags}\n"
    )


def _reload_runcmd():
    """runcmd block that reloads systemd and restarts loxilb with the drop-in."""
    return (
        "runcmd:\n"
        "  - systemctl daemon-reload\n"
        "  - systemctl restart loxilb\n"
    )


def build_bfd_user_data(
    idx, peer_ip, self_ip, bfd_interval=None, bfd_retry=None
):
    """Build per-node cloud-init user_data for native-BFD HA (D-04 default).

    Emits a cloud-config that writes the loxilb systemd drop-in appending
    ``--cluster=<peer_ip> --self=<idx> --ka=<peer_ip>:<self_ip>`` then runs
    ``daemon-reload && restart loxilb`` (mechanism A). ``--cluster`` co-enables
    xSync conntrack sync (D-04). ``bfd_interval``/``bfd_retry`` are injectable
    tunables; ``None`` falls back to the module defaults (live-observed
    100 ms / 3 per 09-SPIKE.md).

    CR-01: ``peer_ip``/``self_ip`` may be ``None`` at pre-boot (the peer VM does
    not exist yet — chicken-and-egg). In that case this emits a VALID standalone
    boot (``--self=idx`` only, no ``--cluster``/``--ka``) rather than a broken
    ``--cluster=None --ka=None:None``; the peer is configured post-boot by the
    U1/09-06 injection mechanism + the 09-05 BFDUp auto-heal reconcile.

    Args:
        idx: this node's 0/1 cluster index (``--self``).
        peer_ip: the OTHER VM's mgmt IP (``--cluster`` / left of ``--ka``); may
            be ``None`` pre-boot (standalone --self emitted, peering deferred).
        self_ip: THIS VM's mgmt IP (right of ``--ka``); may be ``None`` pre-boot.
        bfd_interval: BFD tx interval in µs (defaults to DEFAULT_BFD_INTERVAL).
        bfd_retry: BFD down-detect multiplier (defaults to DEFAULT_BFD_RETRY).

    Returns:
        A ``#cloud-config`` user_data string.
    """
    _validate_idx(idx)
    interval = bfd_interval if bfd_interval is not None else DEFAULT_BFD_INTERVAL
    retry = bfd_retry if bfd_retry is not None else DEFAULT_BFD_RETRY

    # --ka=<remote>:<src> (common.sh:272/287). CR-01: only build the --ka token
    # when BOTH endpoints are known; otherwise _bfd_dropin_block emits standalone
    # --self and ka_suffix is ignored. interval/retry are recorded as a comment
    # so they survive into the rendered user_data (tunable provenance).
    if peer_ip is not None and self_ip is not None:
        ka_suffix = f" --ka={peer_ip}:{self_ip}"
    else:
        ka_suffix = ""
    dropin = _bfd_dropin_block(idx, peer_ip, self_ip, ka_suffix=ka_suffix)

    peer_label = peer_ip if peer_ip is not None else "<deferred U1/09-06>"
    return (
        "#cloud-config\n"
        f"# loxilb: HA mode=bfd self={idx} peer={peer_label} (D-04 native BFD,"
        " xSync via --cluster)\n"
        f"# bfd_interval={interval} bfd_retry={retry}"
        " (09-SPIKE: readiness gate = /config/bfd/all BFDUp)\n"
        "write_files:\n"
        f"{dropin}"
        f"{_reload_runcmd()}"
    )


def build_keepalived_user_data(
    idx,
    peer_ip,
    self_ip,
    vip,
    vip_nic,
    vrid,
    auth_pass,
    preempt=False,
    advert_int=None,
):
    """Build per-node cloud-init user_data for keepalived HA (D-05 alternative).

    Emits a cloud-config that writes:
      1. ``keepalived.conf`` — a ``vrrp_instance default`` block with an
         IDENTICAL ``virtual_router_id``=``vrid`` on BOTH nodes (re-pair
         identity, HA-AS-04), ``auth_pass`` from the caller secret (NEVER the
         insecure sample literal, T-09-01), ``nopreempt`` unless
         ``preempt=True`` (D-06 default — a recovered ex-master rejoins BACKUP).
      2. ``notify.sh`` — POSTs the new role to loxilb ``/config/cistate``
         (mirrors cicd/ha1/notify.sh).
      3. the loxilb systemd drop-in with ``--cluster``/``--self`` (NO ``--ka``)
         so ``clusterMode=true`` and xSync engages (D-05).

    Args:
        idx: this node's 0/1 cluster index (``--self``).
        peer_ip: the OTHER VM's mgmt IP (``--cluster``).
        self_ip: THIS VM's mgmt IP.
        vip: the shared virtual IP keepalived advertises.
        vip_nic: the in-guest NIC the VIP is bound to.
        vrid: virtual_router_id — MUST be identical on both nodes.
        auth_pass: shared VRRP secret (required, non-empty; T-09-01).
        preempt: when False (default, D-06) emit ``nopreempt``.
        advert_int: VRRP advertisement interval (defaults to 1).

    Returns:
        A ``#cloud-config`` user_data string.

    Raises:
        ValueError: if ``auth_pass`` is empty/None (no hard-coded fallback).
    """
    _validate_idx(idx)
    if not auth_pass:
        raise ValueError(
            "loxilb: ha_config keepalived auth_pass is required and must be a "
            "caller-supplied secret (never a hard-coded constant; T-09-01)"
        )
    advert = advert_int if advert_int is not None else 1
    # node-0 starts MASTER, node-1 BACKUP; with nopreempt the survivor keeps VIP.
    state = "MASTER" if idx == 0 else "BACKUP"
    priority = 100 if idx == 0 else 90
    nopreempt_line = "" if preempt else "    nopreempt\n"

    keepalived_conf = (
        "vrrp_instance default {\n"
        f"    state {state}\n"
        f"    interface {vip_nic}\n"
        f"    virtual_router_id {vrid}\n"
        f"    priority {priority}\n"
        f"    advert_int {advert}\n"
        f"{nopreempt_line}"
        "    authentication {\n"
        "        auth_type PASS\n"
        f"        auth_pass {auth_pass}\n"
        "    }\n"
        "    virtual_ipaddress {\n"
        f"        {vip}\n"
        "    }\n"
        f'    notify "{_NOTIFY_PATH}"\n'
        "}\n"
    )

    notify_sh = (
        "#!/bin/bash\n"
        "# loxilb: keepalived notify -> POST role to cistate (mirrors cicd/ha1)\n"
        f"curl -X POST '{_CISTATE_URL}' "
        "-H 'Content-Type: application/json' "
        "-d '{ \"instance\": \"'$2'\", \"state\": \"'$3'\" }'\n"
    )

    # D-05: keepalived alone does NOT engage xSync — also launch loxilb with
    # --cluster/--self (NO --ka) so clusterMode=true (loxinet.go:376).
    dropin = _bfd_dropin_block(idx, peer_ip, self_ip, ka_suffix="")

    def _indent(block):
        return "".join("      " + line + "\n" for line in block.splitlines())

    return (
        "#cloud-config\n"
        f"# loxilb: HA mode=keepalived self={idx} peer={peer_ip} vrid={vrid} "
        "(D-05 keepalived + --cluster for xSync)\n"
        "write_files:\n"
        f"  - path: {_KEEPALIVED_CONF_PATH}\n"
        "    content: |\n"
        f"{_indent(keepalived_conf)}"
        f"  - path: {_NOTIFY_PATH}\n"
        "    permissions: '0755'\n"
        "    content: |\n"
        f"{_indent(notify_sh)}"
        f"{dropin}"
        f"{_reload_runcmd()}"
    )
