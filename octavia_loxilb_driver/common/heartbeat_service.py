"""Periodic operating_status heartbeat cotyledon service (RUNTIME-09 / D-10)."""

import contextlib
import threading
import types

import cotyledon
from octavia_lib.common import constants as lib_consts
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import config as loxilb_config
from octavia_loxilb_driver.common import openstack_sdk_utils, status_pusher

LOG = logging.getLogger(__name__)
CONF = cfg.CONF


# #42: LoxiLB endpoint currState -> Octavia member operating_status.
# loxilb EndPointGetEntry.currState is one of "ok" / "nok" / "red"
# (rules.go: ok=active, nok=probe-failing, red=admin host-state down). An
# admin-disabled Octavia member is OFFLINE regardless of probe result.
_ENDPOINT_STATE_TO_MEMBER_STATUS = {
    "ok": lib_consts.ONLINE,
    "nok": lib_consts.ERROR,
    "red": lib_consts.ERROR,
}


def map_endpoint_state_to_member_status(curr_state, enabled=True):
    """Map a LoxiLB endpoint ``currState`` to an Octavia member operating_status.

    #42: this is the core of per-member health feedback. tempest's
    ``wait_for_status(member1, ONLINE)`` / ``wait_for_status(member2, ERROR)``
    needs the driver to translate loxilb's per-endpoint liveness into member
    operating_status.

    - ``enabled=False`` (admin-disabled member) -> OFFLINE, irrespective of the
      probe result.
    - ``ok`` -> ONLINE ; ``nok`` / ``red`` -> ERROR.
    - unknown / missing state -> None (caller pushes no status, leaving the
      member untouched rather than guessing).
    """
    if not enabled:
        return lib_consts.OFFLINE
    if curr_state is None:
        return None
    return _ENDPOINT_STATE_TO_MEMBER_STATUS.get(str(curr_state).lower())


class HeartbeatService(cotyledon.Service):
    """Periodic heartbeat service that pushes operating_status via DriverLibrary.

    Runs as a single-worker cotyledon Service alongside ConsumerService.
    Every ``heartbeat_interval`` seconds, it enumerates all known LB
    mappings via ``store.list_all_lb_mappings()``, calls
    ``strategy.heartbeat(intent)`` for each, then pushes the resulting
    ``operating_status`` via ``status_pusher.push_lb_status``.

    CRITICAL (D-11 / T-04-05-01): This service MUST NEVER set
    ``provisioning_status``. It calls
    ``push_lb_status(lb_id, provisioning_status=None, operating_status=result)``
    which causes ``status_pusher`` to omit ``provisioning_status`` from the
    DriverLibrary payload, leaving the Octavia-side provisioning state
    untouched.

    Heartbeat interval is constrained to < 60 s by oslo.config
    ``IntOpt(max=59)`` so that ``octavia-health-manager`` never flips
    load-balancers to ``ERROR`` due to missed heartbeats (T-04-05-02).

    Methods:
        run(): Main loop — calls ``_run_one_cycle()`` then waits on stop event.
        _run_one_cycle(): Enumerate LBs, probe each, push operating_status.
        terminate(): Set stop event and delegate to cotyledon.Service.terminate().
    """

    def __init__(self, worker_id, conf, strategy, store):
        """Initialise the heartbeat service.

        Args:
            worker_id: Cotyledon worker identifier (passed by ServiceManager).
            conf: oslo.config ``CONF`` object.
            strategy: BackendStrategy instance (ExternalClusterStrategy or
                AmphoraStyleStrategy) — ``heartbeat(intent)`` is called on it.
            store: ResourceMappingStore instance — ``list_all_lb_mappings()``
                is called to enumerate live LB rows.
        """
        super().__init__(worker_id)
        # Register [loxilb] opts idempotently before reading conf.loxilb.*
        # (same defensive pattern as ConsumerService.__init__).
        loxilb_config.register_opts(conf)
        self.conf = conf
        self.strategy = strategy
        self.store = store
        # CR-05 fix: use threading.Event for interruptible sleep so that
        # cotyledon's SIGTERM -> terminate() wakes the loop immediately
        # instead of waiting up to 59 s for time.sleep() to return.
        self._stop_event = threading.Event()
        LOG.info("loxilb: HeartbeatService initialised (RUNTIME-09/D-10)")

    def run(self):
        """Main loop: probe LBs then wait on stop event for heartbeat_interval.

        Runs until ``terminate()`` sets the stop event. Uses
        ``threading.Event.wait(timeout=interval)`` instead of
        ``time.sleep(interval)`` so that SIGTERM is observed within one poll
        cycle (< 1 s) rather than after up to 59 s of blocked sleep (CR-05).

        The interval is read from ``conf.loxilb.heartbeat_interval``
        (default 30, max 59) so it is always < 60 s.
        """
        LOG.info("loxilb: HeartbeatService run() starting")
        while not self._stop_event.is_set():
            try:
                self._run_one_cycle()
            except Exception as exc:
                # Defensive: a cycle-level exception must not crash the loop.
                LOG.error(
                    "loxilb: HeartbeatService cycle raised unexpected error: %s",
                    exc,
                )
            interval = self.conf.loxilb.heartbeat_interval
            LOG.debug(
                "loxilb: HeartbeatService sleeping %ds until next cycle",
                interval,
            )
            # CR-05 fix: Event.wait wakes immediately when terminate() sets
            # the stop event, eliminating up to 59 s shutdown delay.
            self._stop_event.wait(timeout=interval)

    def _run_one_cycle(self):
        """Probe every known LB and push its operating_status.

        For each row in ``store.list_all_lb_mappings()``:
          1. Build a minimal intent stub: ``SimpleNamespace(id=lb_id)``.
          2. Call ``strategy.heartbeat(intent)`` to get the operating_status
             string (e.g. 'ONLINE' or 'OFFLINE').
          3. On exception: log a WARNING, set operating_status to OFFLINE.
          4. Call ``push_lb_status(lb_id, provisioning_status=None,
             operating_status=<result>)`` — D-11: provisioning_status is
             explicitly ``None`` so status_pusher omits it from the payload.

        T-04-05-03 / Pitfall 6 note: probing is sequential; for v1 scale
        (tens of LBs) this is feasible within a 30 s window given that each
        ``health_check()`` times out via tenacity. A parallel-probe future
        improvement is documented but out of scope for v1.

        Bug #46: enumeration MUST discover every live LB regardless of Octavia
        create order. ``store.list_all_lb_mappings()`` only returns
        ``octavia_resource_type=='loadbalancer'`` rows, which the standard
        empty-LB-then-add-listener flow NEVER writes — so the cycle saw 0 LBs
        and the #42 per-member feedback never ran. See ``_enumerate_lb_ids``.
        """
        lb_ids = self._enumerate_lb_ids()
        # 07-04 (HA-02/HA-03): map bare lb_id -> VIP for the ACTIVE_STANDBY role
        # hook. Only built when the role-hook gate is ON (external +
        # ACTIVE_STANDBY) so SINGLE / amphora_style cycles do no extra store
        # work and the existing heartbeat behavior is byte-for-byte unchanged.
        lb_vips = (
            self._enumerate_lb_vips() if self._role_hook_enabled() else {}
        )
        LOG.debug(
            "loxilb: HeartbeatService cycle — probing %d load balancer(s)",
            len(lb_ids),
        )
        for lb_id in lb_ids:
            # An LB that is being deleted MUST NOT be heartbeated: pushing
            # operating_status=ONLINE, re-pinning its VIP, or — worst of all —
            # auto-healing (failover_pair rebuilds the killed node, see
            # _push_role_status_for_lb) actively FIGHTS the in-flight
            # cascade-delete. The amphora_style failover dim hard-kills the
            # MASTER, which this cycle then "heals" by booting a fresh
            # loxilb-{lb_id} VM faster than the delete reaps it -> the LB wedges
            # in PENDING_DELETE forever with leaked ACTIVE VMs (live-RCA
            # 2026-06-25). Skip the whole probe for PENDING_DELETE/DELETED/absent
            # LBs. Defensive: _lb_is_deleting returns False on any DB error so a
            # transient hiccup never suppresses a live LB.
            if self._lb_is_deleting(lb_id):
                LOG.debug(
                    "loxilb: skipping heartbeat for lb=%s "
                    "(PENDING_DELETE/DELETED/absent — not fighting teardown)",
                    lb_id,
                )
                continue
            # Build a minimal intent stub — heartbeat only needs the LB id.
            intent = types.SimpleNamespace(id=lb_id)
            try:
                operating_status = self.strategy.heartbeat(intent)
            except Exception as exc:
                LOG.warning(
                    "loxilb: heartbeat probe failed lb=%s: %s",
                    lb_id,
                    exc,
                )
                operating_status = lib_consts.OFFLINE

            # #48: an admin_state_up=False LB must report OFFLINE regardless of
            # liveness. Otherwise this heartbeat overwrites the create-flow's
            # OFFLINE push back to ONLINE every cycle, so a disabled-created LB
            # never stays OFFLINE (octavia-tempest LoadBalancerScenarioTest
            # asserts OPERATING_STATUS==OFFLINE while admin-down). The lookup is
            # defensive — on any error it returns True (enabled) so the heartbeat
            # falls back to the liveness result and never crashes the loop.
            if not self._lb_admin_state_up(lb_id):
                operating_status = lib_consts.OFFLINE

            # D-11 CRITICAL: pass provisioning_status=None so the DriverLibrary
            # payload omits the provisioning_status field entirely — heartbeat
            # must NEVER update provisioning_status (T-04-05-01).
            status_pusher.push_lb_status(
                lb_id,
                provisioning_status=None,
                operating_status=operating_status,
            )
            LOG.debug(
                "loxilb: heartbeat pushed lb=%s operating_status=%s",
                lb_id,
                operating_status,
            )

            # #42: per-member operating_status feedback. Best-effort and fully
            # isolated — any failure here must NOT affect the LB-level heartbeat
            # already pushed above.
            try:
                self._push_member_status_for_lb(intent)
            except Exception as exc:
                LOG.warning(
                    "loxilb: member-status feedback failed lb=%s: %s",
                    lb_id,
                    exc,
                )

            # 07-04 (HA-02/HA-03): external ACTIVE_STANDBY cluster-role feedback.
            # Best-effort and fully isolated (mirror the member-status block
            # above) — any failure here must NOT affect the base LB-level
            # heartbeat already pushed, the per-member feedback, or the next LB.
            try:
                self._push_role_status_for_lb(lb_id, lb_vips.get(lb_id))
            except Exception as exc:
                LOG.warning(
                    "loxilb: cistate role feedback failed lb=%s: %s",
                    lb_id,
                    type(exc).__name__,
                )

    def _role_hook_enabled(self):
        """Return True iff the ACTIVE_STANDBY cistate role hook applies.

        Gate (widened 09-05, HA-AS-05): ``default_topology == 'ACTIVE_STANDBY'``
        AND ``deployment_topology in {'external', 'amphora_style'}``:
          * 07-04 case: external ACTIVE_STANDBY (the LoxiLB cluster owns the
            VIP/keepalived; the driver reports role only).
          * 09-05 case (NEW disjunct): amphora_style ACTIVE_STANDBY (the
            driver-managed 2-VM pair) — the role hook is fed a 2-VM probe client
            and ALSO drives the config-gated auto-heal branch (D-07).

        The opts are already registered in ``__init__``; this only reads CONF.
        Defensive: any error (e.g. a conf without the opts) returns False so the
        hook stays off and the existing heartbeat behavior is unchanged.
        """
        try:
            return self.conf.loxilb.default_topology == "ACTIVE_STANDBY" and (
                self.conf.loxilb.deployment_topology == "external"
                or self.conf.loxilb.deployment_topology == "amphora_style"
            )
        except Exception:
            return False

    def _build_pair_probe_client(self, lb_id):
        """Build a fresh probe client targeting BOTH A/S VM mgmt IPs (09-05).

        For amphora_style ACTIVE_STANDBY each LB runs a driver-managed 2-VM pair
        (both VMs share the ``loxilb-{lb_id}`` name). The cistate poller is
        NODE-LOCAL (every node answers only for itself), so it must be handed a
        client whose ``endpoints`` are BOTH VM mgmt IPs — NOT the shared static
        ``self.strategy.api_client`` (which targets the [loxilb] api_endpoints).

        Returns a FRESH LoxiLBAPIClient (thread-safe — never mutates a shared
        client). Returns ``None`` when the pair's VM IPs cannot be resolved so
        the caller degrades to a no-op for that cycle.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
            servers = openstack_sdk_utils.list_loxilb_servers_for_lb(conn, lb_id)
        except Exception:
            return None
        ips = []
        for srv in servers or []:
            try:
                ip = openstack_sdk_utils.get_server_ip(srv)
            except Exception:
                ip = None
            if ip:
                ips.append(ip)
        if not ips:
            return None

        scheme = "https" if getattr(self.conf.loxilb, "api_use_ssl", False) else "http"
        port = getattr(self.conf.loxilb, "api_port", 11111) or 11111
        endpoints = [f"{scheme}://{ip}:{port}" for ip in ips]
        # CR-01: scope endpoints at construction so the connect-time GET /version
        # targets the pair VMs, NOT the default localhost:11111 (refused on an
        # amphora_style worker -> tenacity retry storm that starved this cycle).
        return LoxiLBAPIClient(
            config=self.conf.loxilb, endpoints_override=endpoints
        )

    def _detect_dead_node_idx(self, lb_id):
        """Return the dead A/S node ``--self`` idx (0/1) for ``lb_id``, or None.

        B5 (live-proven 2026-06-08): native BFD reports the SAME cistate
        ``instance`` name (``llb-inst0``) on BOTH nodes, so the dead index CANNOT
        be read from cistate — the previous ``int(instance)`` parse never
        resolved an index, so auto-heal never fired and the hard-killed node was
        never rebuilt. The authoritative signal is the DURABLE Nova-metadata
        ``--self`` stamp: when exactly one pair VM survives in Nova (the other was
        hard-deleted on failover), the dead idx is the stamp no longer present.

        Returns None on a healthy pair (both present) and on any ambiguous state
        (idempotence / skip-rather-than-guess, Pitfall 5). NEVER raises.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
        except Exception:
            return None
        return openstack_sdk_utils.resolve_dead_pair_idx(conn, lb_id)

    def _enumerate_lb_vips(self):
        """Return ``{bare_lb_id: vip}`` for the ACTIVE_STANDBY role hook (07-04).

        WR-02: this now mirrors ``_enumerate_lb_ids``'s UNION source so a VIP is
        resolved for every enumerated LB id — not just LBs that wrote a
        ``loadbalancer``-type mapping row. Under the bug-#46 scenario
        (empty-LB-then-add-listener: only listener/pool/member rows exist) the
        store-only lookup returned ``{}`` and the role hook silently no-op'd for
        EVERY LB; the cluster-role operating_status was then never pushed.

        Resolution per bare lb_id (from ``_enumerate_lb_ids``):
          1. store mapping rows (``.octavia_id`` -> ``.vip``); composite
             ``"{lb_id}:{listener_id}"`` keys reduce to the bare lb_id
             (segment 0), matching ``_enumerate_lb_ids``.
          2. fallback to the Octavia DB (``LoadBalancerRepository.get(...).vip``,
             same defensive pattern as ``_lb_admin_state_up``) for LBs the store
             has no row for.

        Degrade gracefully: an lb_id whose VIP cannot be resolved from EITHER
        source is skipped with a ``LOG.debug`` (the role hook then no-ops for
        that one LB only). Fully isolated: any error returns the VIPs resolved
        so far and NEVER crashes the loop.
        """
        vips: dict[str, str] = {}
        try:
            lb_ids = self._enumerate_lb_ids()

            # Source 1: store mapping rows (bare lb_id via composite split).
            try:
                for row in self.store.list_all_lb_mappings() or []:
                    octavia_id = getattr(row, "octavia_id", None)
                    vip = getattr(row, "vip", None)
                    if not octavia_id or not vip:
                        continue
                    bare = str(octavia_id).split(":", 1)[0]
                    # Keep the first non-empty vip seen for a given bare lb_id.
                    vips.setdefault(bare, vip)
            except Exception as exc:
                LOG.warning(
                    "loxilb: lb-vip store enumeration failed: %s",
                    type(exc).__name__,
                )

            # Source 2: Octavia DB fallback for enumerated ids the store missed
            # (the bug-#46 empty-LB-then-add-listener case).
            for lb_id in lb_ids:
                if lb_id in vips:
                    continue
                db_vip = self._lb_vip_from_db(lb_id)
                if db_vip:
                    vips[lb_id] = db_vip
                else:
                    LOG.debug(
                        "loxilb: ACTIVE_STANDBY role hook — no VIP resolved "
                        "for lb=%s (store+db); skipping this cycle",
                        lb_id,
                    )
        except Exception as exc:
            LOG.warning(
                "loxilb: lb-vip enumeration failed: %s", type(exc).__name__
            )
        return vips

    def _lb_vip_from_db(self, lb_id):
        """Resolve an LB's VIP address from the Octavia DB (WR-02 fallback).

        Mirrors the defensive ``_lb_admin_state_up`` contract: on ANY error
        (octavia DB not importable, session failure, missing row, no VIP) this
        returns ``None`` so ``_enumerate_lb_vips`` skips that LB and the
        heartbeat NEVER crashes. The Octavia data model exposes the VIP address
        as ``.vip.ip_address``.
        """
        try:
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo
        except Exception:
            return None
        try:
            lb_repo = repo.LoadBalancerRepository()
            with db_apis.get_session() as session:
                lb = lb_repo.get(session, id=lb_id)
            if lb is None:
                return None
            vip = getattr(lb, "vip", None)
            return getattr(vip, "ip_address", None) if vip else None
        except Exception as exc:
            LOG.debug(
                "loxilb: WR-02 vip lookup failed lb=%s: %s", lb_id, exc
            )
            return None

    def _push_role_status_for_lb(self, lb_id, vip):
        """07-04 (HA-02/HA-03): push the external ACTIVE_STANDBY cluster role as
        operating_status for ``lb_id``.

        GATED: only runs when ``self.conf.loxilb.deployment_topology ==
        'external'`` AND ``self.conf.loxilb.default_topology == 'ACTIVE_STANDBY'``
        (B3 read path — the opts are already registered; this only reads CONF).
        For any other topology this is a silent no-op so the existing heartbeat
        behavior is unchanged (no cistate poll for SINGLE / amphora_style).

        Inside the gate it consults the 07-03 ``ha/cistate_poller`` (per-node
        poll + reconcile -> ``map_role_to_operating_status``) and pushes the
        mapped operating_status through the SAME single point
        ``status_pusher.push_lb_status``. D-11 CRITICAL: ``provisioning_status``
        is passed as ``None`` so the DriverLibrary payload omits it — the
        heartbeat NEVER touches provisioning_status.

        The whole body is defensive (the caller also wraps it in try/except):
        a missing VIP, an unresolvable client, or a poll failure degrades this
        cycle's role feedback without affecting the base heartbeat.
        """
        # B3 gate — read CONF (opts already registered in __init__).
        if not self._role_hook_enabled():
            return
        if not vip:
            LOG.debug(
                "loxilb: ACTIVE_STANDBY role hook skipped lb=%s — no VIP", lb_id
            )
            return

        # Resolve the cistate probe client. For amphora_style A/S the cluster is
        # a driver-managed 2-VM pair, so build a FRESH client whose endpoints are
        # BOTH VM mgmt IPs (NODE-LOCAL poll). For external A/S the LoxiLB cluster
        # owns the VIP; reuse the strategy's shared static api_client (07-04).
        try:
            deployment = self.conf.loxilb.deployment_topology
        except Exception:
            deployment = None

        if deployment == "amphora_style":
            # Per-LB topology guard (coexistence / Pitfall 4): the A/S role
            # mapping (ONLINE = exactly one MASTER in the BFD pair) only applies
            # to an actual ACTIVE_STANDBY LB. A SINGLE-flavor LB on an
            # ACTIVE_STANDBY-default cloud is a standalone loxilb (no BFD cluster,
            # no MASTER role); its operating_status must come from the BASE
            # amphora_style health poll, NOT this role mapping — which would map
            # the non-MASTER standalone to OFFLINE and flip a healthy SINGLE LB
            # OFFLINE. Topology is PER-LB (from the flavor), NOT the cloud-wide
            # default_topology. The driver-created server group (loxilb-as-{lb_id},
            # made ONLY by pair_bootstrap) is the authoritative per-LB A/S marker;
            # absent => SINGLE => skip the role hook (leave base status untouched).
            try:
                _conn = openstack_sdk_utils.get_sdk_connection()
                if openstack_sdk_utils.get_server_group_for_lb(_conn, lb_id) is None:
                    LOG.debug(
                        "loxilb: A/S role hook skipped lb=%s — SINGLE-flavor "
                        "(no anti-affinity pair group); base operating_status kept",
                        lb_id,
                    )
                    return
            except Exception:
                # Cannot confirm A/S -> do NOT override the base status (degrade safe).
                return
            # FRESH per-cycle client — own it so its loxilb requests.Session
            # pool is closed after use (else it leaks every 30s cycle, per LB).
            client = self._build_pair_probe_client(lb_id)
            _owned_probe_client = client
        else:
            # Resolve the LoxiLBAPIClient from the strategy the service already
            # holds — do NOT construct a competing push loop / cotyledon service
            # (RESEARCH Open Q3). ExternalClusterStrategy exposes ``.api_client``.
            # This client is SHARED (strategy-owned) — do NOT close it here.
            client = getattr(self.strategy, "api_client", None) or getattr(
                self.strategy, "_api_client", None
            )
            _owned_probe_client = None
        if client is None:
            LOG.debug(
                "loxilb: ACTIVE_STANDBY role hook skipped lb=%s — no client",
                lb_id,
            )
            return

        # Lazy import to avoid import-time coupling to the ha/ package.
        from octavia_loxilb_driver.ha import cistate_poller

        roles = cistate_poller.poll_cluster_roles(client)
        # Release the per-cycle probe client's loxilb HTTP pool right after the
        # poll (the only use of ``client``); the SDK conn it held is the shared
        # thread-local one and is intentionally left open.
        if _owned_probe_client is not None:
            with contextlib.suppress(Exception):
                _owned_probe_client.close()
            _owned_probe_client = None
        # amphora_style runs NATIVE BFD, where loxilb reports cistate.vip=0.0.0.0
        # always (cluster.go:99) — the VIP is owned on the datapath via the LB
        # rule, not the CI .vip field. So the ONLINE signal is "exactly one
        # MASTER in the pair", NOT VIP ownership. External keepalived/BGP
        # clusters keep the strict VIP-ownership check.
        operating_status = cistate_poller.map_role_to_operating_status(
            roles, vip, require_vip_ownership=(deployment != "amphora_style")
        )

        # D-11 CRITICAL: provisioning_status=None so the payload omits it.
        status_pusher.push_lb_status(
            lb_id,
            provisioning_status=None,
            operating_status=operating_status,
        )
        LOG.debug(
            "loxilb: ACTIVE_STANDBY role pushed lb=%s operating_status=%s",
            lb_id,
            operating_status,
        )

        # B3 chained-failover closure: re-pin the VIP onto the CURRENT master
        # every cycle (idempotent). The master can change AFTER pair_bootstrap/
        # failover_pair ran (re-election, or the rebuilt node winning MASTER);
        # without a continuous reconcile the VIP drifts onto BOTH nodes across a
        # chained failover -> OVN ARP ambiguity -> black hole. amphora_style only.
        if deployment == "amphora_style":
            reconcile = getattr(self.strategy, "reconcile_master_vip_pin", None)
            if callable(reconcile):
                try:
                    reconcile(lb_id, vip)
                except Exception as exc:  # never disturb the cycle
                    LOG.debug(
                        "loxilb: VIP-pin reconcile lb=%s degraded: %s",
                        lb_id,
                        type(exc).__name__,
                    )

        # 09-05 (HA-AS-05 / D-07): config-gated idempotent auto-heal. For an
        # amphora_style A/S pair, when a node is dead (cistate poll shows a
        # missing index) AND auto_heal_enabled is True, rebuild ONLY the dead
        # node via strategy.failover_pair — the SAME method Octavia's
        # loadbalancer_failover API converges on (Pitfall 5, cannot diverge).
        #
        # Pitfall-5 discipline:
        #   (a) idempotent — _detect_dead_node_idx returns None on a healthy pair
        #       so a re-run is a no-op.
        #   (b) the rebuild path (failover_pair) pushes status; the heartbeat
        #       NEVER touches provisioning_status (the role push above is the only
        #       push here and uses provisioning_status=None, D-11).
        #   (c) config-gated by auto_heal_enabled (default True, D-07) so an
        #       operator can defer to external orchestration.
        #   (d) fully isolated — a failover_pair failure is logged, never crashes
        #       the cycle (the caller also wraps this in try/except).
        if deployment != "amphora_style":
            return
        try:
            auto_heal = self.conf.loxilb.auto_heal_enabled
        except Exception:
            auto_heal = False
        if not auto_heal:
            return
        failover_pair = getattr(self.strategy, "failover_pair", None)
        if not callable(failover_pair):
            return

        dead_idx = self._detect_dead_node_idx(lb_id)
        if dead_idx is None:
            return  # healthy pair (or ambiguous) — no-op (idempotence)

        # Bound the rebuild's BFD-ready wait FAR below vm_boot_timeout. This
        # failover_pair call is SYNCHRONOUS on this single-threaded loop, so a
        # full-vm_boot_timeout (600s) BFD spin blocks every subsequent heartbeat
        # cycle and starves detection of a SECOND consecutive dead node (debug
        # round2-autoheal-latency: it delayed round-2 detection ~10 min, blowing
        # the gate RECOVER ceiling). _wait_bfd_up already degrades best-effort on
        # timeout. Manual Octavia loadbalancer_failover (off this loop) keeps the
        # full timeout (bfd_timeout=None).
        try:
            bfd_timeout = self.conf.loxilb.auto_heal_bfd_timeout
        except Exception:
            bfd_timeout = None
        try:
            LOG.info(
                "loxilb: auto-heal rebuilding dead A/S node lb=%s idx=%s "
                "(D-07 -> failover_pair, bfd_timeout=%s)",
                lb_id,
                dead_idx,
                bfd_timeout,
            )
            failover_pair(lb_id, dead_idx, bfd_timeout=bfd_timeout)
        except Exception as exc:
            LOG.warning(
                "loxilb: auto-heal failover_pair failed lb=%s idx=%s: %s "
                "(isolated; cycle continues)",
                lb_id,
                dead_idx,
                type(exc).__name__,
            )

    def _enumerate_lb_ids(self):
        """Return the distinct set of bare lb_ids to probe this cycle (#46).

        Two enumeration sources are unioned so the heartbeat finds every live LB
        regardless of Octavia create order:

        1. ``strategy.list_live_lb_ids()`` — the authoritative source for
           lifecycle-owning strategies (AmphoraStyle lists its ``loxilb-{lb_id}``
           VMs). This yields the REAL bare lb_id even when NO
           ``octavia_resource_type=='loadbalancer'`` mapping row exists (the Bug
           #46 failing case: empty-LB-then-add-listener writes only
           listener/pool/member rows). The bare lb_id is exactly what
           ``heartbeat``/``member_health`` need for the per-LB mgmt-IP lookup.

        2. ``store.list_all_lb_mappings()`` — loadbalancer-type mapping rows, for
           strategies that do not enumerate a backend (ExternalCluster returns
           ``set()`` from list_live_lb_ids) and as a belt-and-braces supplement.
           The row ``octavia_id`` may be a composite ``"{lb_id}:{listener_id}"``
           (loadbalancer_driver._lb_listener_mapping_key) or a bare lb_id
           (recovery path); split on ``:`` to recover the bare lb_id that the
           VM mgmt-IP lookup requires.

        Each source is isolated: a failure in one must not suppress the other.
        """
        lb_ids: set[str] = set()

        # Source 1: strategy-owned live backends (real bare lb_ids).
        list_live = getattr(self.strategy, "list_live_lb_ids", None)
        if callable(list_live):
            try:
                live = list_live()
                if live:
                    lb_ids.update(str(x) for x in live if x)
            except Exception as exc:
                LOG.warning(
                    "loxilb:#46 strategy.list_live_lb_ids failed: %s", exc
                )

        # Source 2: loadbalancer-type mapping rows (bare lb_id via composite split).
        try:
            for row in self.store.list_all_lb_mappings() or []:
                octavia_id = getattr(row, "octavia_id", None)
                if not octavia_id:
                    continue
                # Composite PK "{lb_id}:{listener_id}" -> bare lb_id is segment 0.
                lb_ids.add(str(octavia_id).split(":", 1)[0])
        except Exception as exc:
            LOG.warning(
                "loxilb:#46 store.list_all_lb_mappings failed: %s", exc
            )

        return lb_ids

    def _lb_is_deleting(self, lb_id):
        """Return True iff the LB is being deleted / gone (skip the heartbeat).

        True when the Octavia DB row is ``PENDING_DELETE`` / ``DELETED`` OR the
        row is absent entirely (a phantom enumerated only from a lingering VM
        name). In all three cases the heartbeat must NOT push status, re-pin the
        VIP, or auto-heal — doing so fights the in-flight cascade-delete and
        wedges the LB in PENDING_DELETE with leaked VMs (live-RCA 2026-06-25).

        Defensive contract (mirrors ``_lb_admin_state_up`` inverted): on ANY
        error — octavia DB not importable, session failure, lookup raise —
        return ``False`` (treat as a live LB) so a transient DB hiccup NEVER
        suppresses a real LB's heartbeat. The Octavia data model exposes the
        lifecycle state as ``.provisioning_status``.
        """
        try:
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo
        except Exception:
            return False
        try:
            lb_repo = repo.LoadBalancerRepository()
            with db_apis.get_session() as session:
                lb = lb_repo.get(session, id=lb_id)
            if lb is None:
                # No DB row -> nothing to manage; skip so we never re-pin or
                # auto-heal a phantom LB whose VM(s) are merely mid-teardown.
                return True
            status = getattr(lb, "provisioning_status", None)
            return status in (lib_consts.PENDING_DELETE, lib_consts.DELETED)
        except Exception as exc:
            LOG.debug(
                "loxilb: provisioning_status lookup failed lb=%s: %s — "
                "treating as live (heartbeat proceeds)",
                lb_id,
                exc,
            )
            return False

    def _lb_admin_state_up(self, lb_id):
        """Return the LB's ``admin_state_up`` (#48) from the Octavia DB.

        Used by ``_run_one_cycle`` to force ``operating_status=OFFLINE`` for an
        admin-disabled LB instead of overwriting it with the liveness result.

        Defensive contract: on ANY error (octavia DB not importable, session
        failure, missing row) this returns ``True`` (treat as enabled) so the
        heartbeat falls back to the liveness probe and NEVER crashes the loop.
        The Octavia data model exposes ``admin_state_up`` as ``.enabled``.
        """
        try:
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo
        except Exception:
            return True
        try:
            lb_repo = repo.LoadBalancerRepository()
            with db_apis.get_session() as session:
                lb = lb_repo.get(session, id=lb_id)
            if lb is None:
                return True
            return getattr(lb, "enabled", True)
        except Exception as exc:
            LOG.debug(
                "loxilb:#48 admin_state lookup failed lb=%s: %s — "
                "treating as enabled",
                lb_id,
                exc,
            )
            return True

    def _push_member_status_for_lb(self, intent):
        """#42: push per-member operating_status derived from loxilb ep health.

        For the given LB intent:
          1. ``strategy.member_health(intent)`` -> ``{endpoint_ip: currState}``
             read live from the LB's loxilb VM (GET /config/endpoint/all).
          2. ``store.list_all_member_mappings()`` enumerates known members; each
             is matched by ``endpoint_ip`` to its loxilb currState.
          3. ``map_endpoint_state_to_member_status`` translates state + the
             member ``enabled`` flag -> ONLINE/ERROR/OFFLINE.
          4. A single ``push_status_batch`` carries the members payload (D-11:
             operating_status only, NO provisioning_status).

        Defensive: if the strategy has no ``member_health``, or it returns a
        non-mapping, or the store has no ``list_all_member_mappings``, this is a
        silent no-op (preserves LB-only heartbeat behaviour).
        """
        member_health = getattr(self.strategy, "member_health", None)
        if not callable(member_health):
            return
        health = member_health(intent)
        if not isinstance(health, dict):
            return

        list_members = getattr(self.store, "list_all_member_mappings", None)
        if not callable(list_members):
            return
        rows = list_members()
        try:
            rows = list(rows)
        except TypeError:
            return

        member_resources = []
        for row in rows:
            ip = getattr(row, "endpoint_ip", None)
            member_id = getattr(row, "member_id", None)
            if not ip or not member_id:
                continue
            if ip not in health:
                continue  # member not part of this LB's loxilb endpoints
            # #51: a member whose pool has NO health monitor must NOT have its
            # operating_status derived from the loxilb endpoint state. The
            # create-flow set it NO_MONITOR; pushing ONLINE/ERROR here would
            # overwrite that (the RUN6 NO_MONITOR!=ONLINE race). has_health_monitor
            # is False only for an explicitly-unmonitored member; missing/None
            # (rows written before the column existed, or a MagicMock in tests)
            # is treated as monitored (True) so an already-monitored member is
            # never silently suppressed.
            has_hm = getattr(row, "has_health_monitor", True)
            if has_hm is False:
                continue  # leave the unmonitored member at its NO_MONITOR
            enabled = getattr(row, "enabled", True)
            status = map_endpoint_state_to_member_status(
                health.get(ip), enabled=enabled
            )
            if status is None:
                continue
            member_resources.append(
                {"id": member_id, "operating_status": status}
            )

        if member_resources:
            # D-11: operating_status only — no provisioning_status key.
            status_pusher.push_status_batch({"members": member_resources})
            LOG.debug(
                "loxilb: pushed operating_status for %d member(s) lb=%s",
                len(member_resources),
                getattr(intent, "id", None),
            )

    def terminate(self):
        """Terminate the heartbeat service.

        CR-05 fix: set the stop event before delegating to the cotyledon
        base-class terminate(). This wakes run()'s Event.wait() immediately
        so the loop exits within milliseconds, eliminating the up-to-59 s
        shutdown delay caused by time.sleep().
        """
        LOG.info("loxilb: HeartbeatService terminating")
        self._stop_event.set()
        super().terminate()
