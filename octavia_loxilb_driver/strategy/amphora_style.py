"""AmphoraStyleStrategy — VM-per-LB lifecycle for Phase 4 (AMPH-01..04, VIP-02).

Implements get_sub_drivers, bootstrap, teardown, heartbeat, and failover.
"""

import types
from typing import Any

from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging
from taskflow import task
from taskflow.patterns import linear_flow
from tenacity import retry, stop_after_delay, wait_fixed

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import (
    constants as loxilb_constants,
)
from octavia_loxilb_driver.common import (
    exceptions,
    ha_config,
    openstack_sdk_utils,
    status_pusher,
)
from octavia_loxilb_driver.controller.worker.tasks.loxilb_compute_tasks import (
    LoxiLBComputeCreate,
    LoxiLBComputeDelete,
)
from octavia_loxilb_driver.controller.worker.tasks.loxilb_network_tasks import (
    LoxiLBAllocateVIP,
    LoxiLBDeallocateVIP,
    LoxiLBPlugVIPPort,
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

# B3 (debug: as-vip-arp-master-only-pin): the loxilb VM's data NIC on the
# VIP/tenant network. The A/S VIP/32 must live on EXACTLY ONE node's data NIC
# kernel address (the elected MASTER) so OVN ARP-resolves the VIP
# deterministically; pinning it on BOTH nodes black-holes the VIP.
DEFAULT_DATA_INTERFACE = "ens7"


class LoxiLBHealthPoll(task.Task):
    """TaskFlow task that polls LoxiLB health until VM is ready or timeout.

    NOTE: /netlox/v1/status/health does NOT exist in the vendored LoxiLB swagger
    (3rdparty/loxilb/api/swagger.yml, A2). Using health_check() ->
    GET /netlox/v1/version as the liveness signal.
    Flag for LoxiLB team review to add a dedicated /status/health endpoint.

    CRITICAL (B3 / double-delete prevention): revert() is a no-op.
    In a linear_flow, when LoxiLBHealthPoll raises on timeout, TaskFlow
    automatically runs the revert() of all previously-executed tasks in reverse
    order, meaning LoxiLBComputeCreate.revert() (which deletes the VM) is called
    automatically.  If LoxiLBHealthPoll.revert() also called
    LoxiLBComputeDelete.execute(lb_id), that would be a second delete on the
    same VM.  The revert() here must remain a no-op.
    """

    def __init__(self, api_client, config, **kwargs):
        """Store api_client and config for use in execute.

        Args:
            api_client: A LoxiLBAPIClient targeting the bootstrap endpoints.
            config: The CONF.loxilb group proxy.
        """
        super().__init__(**kwargs)
        self._api_client = api_client
        self._config = config

    def execute(self, lb_id, loxilb_server):
        """Poll LoxiLB health until healthy or vm_boot_timeout elapses.

        Uses tenacity stop_after_delay(vm_boot_timeout) and
        wait_fixed(health_poll_interval).  On timeout, pushes ERROR status and
        raises LoxiLBTimeoutException to trigger TaskFlow compensation
        (AMPH-03/D-09).

        Args:
            lb_id: Load-balancer UUID (for status push on timeout).
            loxilb_server: the booted LoxiLB Nova server (from LoxiLBComputeCreate
                via the flow store) — its mgmt IP is where loxilb actually
                listens. CRITICAL: in amphora_style, loxilb runs INSIDE this VM,
                so the bootstrap api_client (which targets the static
                [loxilb] api_endpoints, e.g. localhost:11111) would poll an
                address where nothing listens and time out forever. Build a fresh
                probe client targeted at the VM IP — the same pattern heartbeat()
                uses. Live-confirmed c5.metal 2026-06-01: loxilb answered
                GET /netlox/v1/config/loadbalancer/all on the VM IP while the
                bootstrap localhost poll failed.
        """
        vm_boot_timeout = getattr(self._config, "vm_boot_timeout", 600)
        health_poll_interval = getattr(self._config, "health_poll_interval", 5)

        # Resolve the VM's management IP and target a fresh probe client at it.
        from octavia_loxilb_driver.common import openstack_sdk_utils

        # WR-03: resolve the IP from THIS node's server object (passed via the
        # flow store as loxilb_server_0 / loxilb_server_1) so each per-node
        # health-poll verifies ITS OWN VM. The prior code re-queried
        # get_loxilb_server_ip(conn, lb_id), which returns the FIRST server
        # matching the shared loxilb-{lb_id} name — so in a pair BOTH polls hit
        # node 0 and node 1 was never independently verified. Fall back to the
        # by-name lookup only when the server object has no resolvable address
        # (preserves the SINGLE path and is robust to a freshly-booted server
        # whose addresses are not yet populated).
        vm_ip = None
        if loxilb_server is not None:
            try:
                vm_ip = openstack_sdk_utils.get_server_ip(loxilb_server)
            except Exception:
                vm_ip = None
        conn = openstack_sdk_utils.get_sdk_connection()
        if not vm_ip:
            server_id = getattr(loxilb_server, "id", None)
            if server_id:
                try:
                    refreshed = conn.compute.get_server(server_id)
                    vm_ip = openstack_sdk_utils.get_server_ip(refreshed)
                except Exception:
                    vm_ip = None
        if not vm_ip:
            # Last resort (SINGLE path / unresolved server): by-name lookup.
            vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, lb_id)
        if not vm_ip:
            raise exceptions.LoxiLBTimeoutException(
                endpoint=f"loadbalancer:{lb_id}",
                timeout_value=vm_boot_timeout,
                operation="resolve LoxiLB VM management IP",
            )
        scheme = "https" if getattr(self._config, "api_use_ssl", False) else "http"
        port = getattr(self._config, "api_port", 11111) or 11111
        vm_endpoint = f"{scheme}://{vm_ip}:{port}"
        # CR-01: scope at construction (avoid the localhost:11111 version probe).
        probe_client = LoxiLBAPIClient(
            config=self._config, endpoints_override=[vm_endpoint]
        )
        LOG.info(
            "loxilb:amphora health poll targeting VM endpoint %s (lb=%s)",
            vm_endpoint, lb_id,
        )

        # Inner function decorated with tenacity so stop/wait config is applied.
        @retry(
            stop=stop_after_delay(vm_boot_timeout),
            wait=wait_fixed(health_poll_interval),
            reraise=True,
        )
        def _poll():
            if not probe_client.health_check():
                raise exceptions.LoxiLBTimeoutException(
                    endpoint=vm_endpoint,
                    timeout_value=vm_boot_timeout,
                    operation=f"health poll for loadbalancer {lb_id}",
                )

        try:
            _poll()
        except Exception:
            LOG.warning(
                "loxilb:amphora bootstrap health poll timed out lb=%s "
                "vm_boot_timeout=%s; raising to trigger TaskFlow revert (AMPH-03/D-09)",
                lb_id,
                vm_boot_timeout,
            )
            # CR-02 fix: do NOT push ERROR here. bootstrap()'s outer except
            # handler is the single canonical ERROR push point (D-15).
            # Pushing here caused a double ERROR push on every health-poll
            # timeout (health poll + bootstrap outer catch = 2 pushes).
            raise

    def revert(self, *args, **kwargs):
        """No-op — TaskFlow linear_flow compensation handles VM deletion.

        CRITICAL (B3 / double-delete prevention): do NOT call
        LoxiLBComputeDelete or delete_vm here.  TaskFlow automatically calls
        LoxiLBComputeCreate.revert() which deletes the VM.  Adding a second
        delete here would result in two delete calls on the same VM.
        """
        return


class AmphoraStyleStrategy(BackendStrategy):
    """Amphora-style (VM-per-LB) LoxiLB strategy (AMPH-01..04, VIP-01/VIP-02).

    Implements VM-per-LB lifecycle: Nova boot -> VIP AAP plumb -> LoxiLB
    health gate -> ACTIVE, with reversible TaskFlow compensation on failure
    (AMPH-01/AMPH-02).

    Thread safety (W3 fix): heartbeat() constructs a fresh LoxiLBAPIClient
    instance per call and never mutates self._api_client.endpoints.

    Methods:
        get_sub_drivers(): Return the five standard sub-driver instances.
        bootstrap(intent): Boot a LoxiLB VM and gate on health check.
        teardown(intent, cascade): Delete LoxiLB VM and deallocate VIP.
        heartbeat(intent): Probe VM health; return ONLINE or OFFLINE.
        failover(lb_id): Tear down old VM, boot fresh VM, replay child
            resources from Octavia DB (AMPH-04/D-13/B6).
    """

    def __init__(self, api_client, resource_mapper, config):
        """Store the dependency triple and instantiate sub-drivers.

        Args:
            api_client: A LoxiLBAPIClient instance.
            resource_mapper: A ResourceMappingStore instance.
            config: The CONF.loxilb oslo.config group proxy.
        """
        self._api_client = api_client
        self._resource_mapper = resource_mapper
        self._config = config

        # Instantiate the five sub-drivers using the same (api_client,
        # resource_mapper, config) triple as ExternalClusterStrategy (AMPH-01).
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
        """Return the five sub-driver instances for this strategy (AMPH-01)."""
        return SubDrivers(
            lb=self.loadbalancer_driver,
            listener=self.listener_driver,
            pool=self.pool_driver,
            member=self.member_driver,
            healthmonitor=self.healthmonitor_driver,
        )

    def bootstrap(self, intent: LoadBalancer) -> None:
        """Provision a LoxiLB VM for *intent* (AMPH-01/AMPH-02/AMPH-03/D-07).

        Flow:
          LoxiLBComputeCreate -> LoxiLBAllocateVIP
            -> (LoxiLBPlugVIPPort if vip_mode='l2_aap') -> LoxiLBHealthPoll

        On any exception, TaskFlow linear_flow compensation runs revert() on
        all previously-executed tasks in reverse order. LoxiLBComputeCreate
        .revert() deletes the VM — LoxiLBHealthPoll.revert() is a no-op to
        prevent double-delete (B3).

        D-08: image_id from config or first image matching image_tag.
        VIP-02 Pitfall 3: LoxiLBPlugVIPPort is skipped when vip_mode='bgp'.

        Args:
            intent: The LoadBalancer intent whose backend to provision.

        Raises:
            Exception: Propagated from TaskFlow after pushing ERROR status
                to Octavia (D-15).
        """
        try:
            # D-08: resolve image tag (prefer image_id; fall back to image_tag).
            image_tag = getattr(self._config, "image_id", None) or None
            if not image_tag:
                conn = openstack_sdk_utils.get_sdk_connection()
                tag = getattr(self._config, "image_tag", "loxilb")
                image = openstack_sdk_utils.find_image_by_tag(conn, tag)
                image_tag = image.id if image else tag

            flavor_name = getattr(self._config, "flavor_id", "")
            vip_mode = getattr(self._config, "vip_mode", "l2_aap")

            # Build linear_flow: compute -> VIP alloc -> (AAP plug) -> health poll.
            # TaskFlow wires execute() args by name from the store + each task's
            # `provides`. The tasks RETURN their product but declared no
            # `provides`, so the chain was unsatisfiable: LoxiLBAllocateVIP /
            # LoxiLBPlugVIPPort require `loxilb_server` (the VM) and
            # LoxiLBPlugVIPPort requires `loxilb_vip_port` (the allocated port),
            # but nothing produced them -> MissingDependencies, bootstrap never
            # ran. Declare provides at instantiation so the products land in the
            # flow store. Live-confirmed c5.metal 2026-06-01.
            flow = linear_flow.Flow("amphora-bootstrap")
            flow.add(LoxiLBComputeCreate(provides="loxilb_server"))
            flow.add(LoxiLBAllocateVIP(provides="loxilb_vip_port"))
            if vip_mode == "l2_aap":
                # VIP-02: plumb VIP via Neutron AAP when in l2_aap mode.
                # Skipped for vip_mode='bgp' (VIP-01) — BGP advertises the VIP.
                flow.add(LoxiLBPlugVIPPort())
            flow.add(
                LoxiLBHealthPoll(
                    api_client=self._api_client,
                    config=self._config,
                )
            )

            store = {
                "lb_id": intent.id,
                "image_tag": image_tag,
                "flavor_name": flavor_name,
                "vip_subnet_id": intent.vip_subnet_id,
                # Per-LB topology gate for LoxiLBPlugVIPPort's in-guest VIP/32
                # pin: this is the SINGLE single-VM path, so the VIP/32 is
                # always pinned on the data NIC regardless of the cloud-wide
                # CONF.loxilb.default_topology (taskflow injects this into the
                # optional execute() arg by name).
                "loadbalancer_topology": "SINGLE",
            }

            # base_taskflow imported lazily — octavia package not always installed
            # at driver import time (local dev env).
            from octavia.common import base_taskflow as _btf

            engine = _btf.BaseTaskFlowEngine().taskflow_load(flow, store=store)
            engine.run()

        except Exception:
            # D-15: push ERROR on any bootstrap exception, then re-raise.
            LOG.error(
                "loxilb:amphora bootstrap failed for lb=%s; pushing ERROR (D-15)",
                intent.id,
            )
            status_pusher.push_lb_status(
                intent.id, provisioning_status=lib_consts.ERROR
            )
            raise

    def teardown(
        self,
        intent: LoadBalancer,
        cascade: bool,
        deallocate_vip: bool = True,
    ) -> None:
        """Delete the LoxiLB VM and (optionally) deallocate VIP (AMPH-01).

        Flow: LoxiLBComputeDelete [-> LoxiLBDeallocateVIP]

        Teardown is best-effort: errors are logged but ERROR status is NOT
        pushed (deletion is considered complete even on partial failure).

        Args:
            intent: The LoadBalancer intent whose backend to tear down.
            cascade: Whether to cascade-delete child resources (passed through
                but teardown always removes the VM regardless).
            deallocate_vip: When True (LB-delete path), also delete the
                Octavia-owned VIP Neutron port via LoxiLBDeallocateVIP. When
                False (FAILOVER path — debug: failover-db-orm-field-mismatch
                cascade #1), the VIP port MUST be PRESERVED: the LB is not going
                away, only the VM is being replaced, and bootstrap's
                LoxiLBAllocateVIP RETRIEVES (does not create) the existing
                ``octavia-lb-{lb_id}`` port to re-plug it (AAP) onto the fresh
                VM. Deleting it in failover left bootstrap unable to find the
                port ("Could not find VIP port for load balancer") and crashed
                the rebuild — live c5.metal 2026-06-04.
        """
        try:
            flow = linear_flow.Flow("amphora-teardown")
            flow.add(LoxiLBComputeDelete())
            if deallocate_vip:
                flow.add(LoxiLBDeallocateVIP())

            store = {
                "lb_id": intent.id,
                "vip_port_id": intent.vip_port_id,
            }

            # base_taskflow imported lazily — octavia package not always installed
            # at driver import time (local dev env).
            from octavia.common import base_taskflow as _btf

            engine = _btf.BaseTaskFlowEngine().taskflow_load(flow, store=store)
            engine.run()

        except Exception:
            LOG.error(
                "loxilb:amphora teardown failed for lb=%s (best-effort; not retried)",
                intent.id,
            )

    # ------------------------------------------------------------------
    # Phase 9 — ACTIVE_STANDBY pair lifecycle (HA-AS-02 / HA-AS-03).
    # EXTENDS the single-VM bootstrap()/teardown() above: "call the single-VM
    # thing twice, parameterized by node index." Do NOT rewrite the single path.
    # ------------------------------------------------------------------

    def _build_node_user_data(self, idx, peer_ip, self_ip, intent):
        """Build per-node HA cloud-init keyed on idx (0/1) and CONF.loxilb.ha_mode.

        bfd (default, D-04): build_bfd_user_data(idx, peer, self, ...).
        keepalived (D-05): build_keepalived_user_data(...) — also emits the
        loxilb --cluster/--self drop-in so xSync engages (keepalived alone does
        not). The peer IP may be ``None`` pre-boot (Pitfall 1 chicken-and-egg);
        the cloud-init drop-in is reconciled by the post-boot BFDUp gate and the
        09-05 auto-heal path — the per-node identity (idx) is the load-bearing
        part the builder needs.
        """
        ha_mode = getattr(self._config, "ha_mode", loxilb_constants.DEFAULT_HA_MODE)
        if ha_mode == loxilb_constants.HA_MODE_KEEPALIVED:
            return ha_config.build_keepalived_user_data(
                idx,
                peer_ip,
                self_ip,
                vip=getattr(intent, "vip_address", None),
                vip_nic=getattr(self._config, "vip_nic", "eth1"),
                vrid=getattr(self._config, "keepalived_vrid", 101),
                auth_pass=getattr(self._config, "auth_pass", None),
                preempt=getattr(self._config, "preempt", False),
            )
        return ha_config.build_bfd_user_data(
            idx,
            peer_ip,
            self_ip,
            bfd_interval=getattr(self._config, "bfd_interval", None),
            bfd_retry=getattr(self._config, "bfd_retry", None),
        )

    def pair_bootstrap(self, intent: LoadBalancer, availability_zone: str | None = None) -> None:
        """Provision a 2-VM anti-affinity A/S LoxiLB pair (HA-AS-02/HA-AS-03).

        Mirrors ``bootstrap():251-277`` but "twice, parameterized by node index":
          1. create ONE anti-affinity server group (D-08), store sg_id.
          2. allocate the shared VIP ONCE (LoxiLBAllocateVIP, provides=...).
          3. boot TWO VMs (LoxiLBComputeCreate x2) with distinct provides
             (loxilb_server_0/loxilb_server_1), scheduler_hints={"group": sg_id},
             availability_zone, and per-node HA user_data (ha_config) keyed on
             CONF.loxilb.ha_mode (Pitfall 1).
          4. AAP the shared VIP on BOTH base ports (LoxiLBPlugVIPPort x2 in
             l2_aap; skipped for bgp — VIP advertised, VIP-01).
          5. health-poll BOTH VM mgmt IPs (LoxiLBHealthPoll x2, W3-safe probe).
          6. gate on the xSync-ready signal: GET /config/bfd/all state==BFDUp
             (09-SPIKE — cistate .sync is null when idle), with a bounded
             tenacity fallback that degrades to best-effort (D-02) — never hangs.
          7. dual idempotent DB-replay onto BOTH VM mgmt IPs (HA-AS-03).

        Honors the provides= discipline (MissingDependencies guard) and the
        single canonical ERROR-push (D-15). The compute/AAP/health tasks are
        scheduled once per node; the VIP is allocated once and shared.
        """
        sg = None
        try:
            conn = openstack_sdk_utils.get_sdk_connection()

            # 1. anti-affinity server group (D-08), owned by this strategy. Policy
            # is operator-tunable ([loxilb] anti_affinity_policy); default
            # soft-anti-affinity so a single-compute-host cloud (DevStack/testbed)
            # can co-locate the pair instead of NoValidHost-ing the second VM, while
            # multi-host clouds can opt into hard host separation.
            aa_policy = getattr(
                self._config, "anti_affinity_policy", "soft-anti-affinity"
            )
            sg = openstack_sdk_utils.create_server_group(
                conn, intent.id, policy=aa_policy
            )
            sg_id = getattr(sg, "id", None)
            LOG.info(
                "loxilb:amphora pair_bootstrap created anti-affinity group %s "
                "for lb=%s",
                sg_id,
                intent.id,
            )

            # Resolve image (same as the single path, D-08).
            image_tag = getattr(self._config, "image_id", None) or None
            if not image_tag:
                tag = getattr(self._config, "image_tag", "loxilb")
                image = openstack_sdk_utils.find_image_by_tag(conn, tag)
                image_tag = image.id if image else tag

            flavor_name = getattr(self._config, "flavor_id", "")
            vip_mode = getattr(self._config, "vip_mode", "l2_aap")

            # CR-01 / Pitfall 1 / A5: the peer IP is fundamentally NOT knowable
            # pre-boot — neither VM exists yet (chicken-and-egg). The prior code
            # pre-resolved a SINGLE get_loxilb_server_ip (None on a fresh pair)
            # and passed it as BOTH self_ip AND peer_ip for BOTH nodes, which
            # baked a broken ``--cluster=None --ka=None:None`` (or a single stale
            # IP mis-applied to both nodes) into cloud-init.
            #
            # Pass peer/self as None: ha_config.build_bfd_user_data now emits a
            # VALID standalone boot (``--self=idx`` only, no ``--cluster``/``--ka``)
            # for each node — distinct per node by the load-bearing --self index.
            # The actual peering (real per-node IPs) is established POST-boot by
            # the U1/09-06 injection mechanism (provisional Mechanism A, owned by
            # the 09-06 live c5.metal gate) and reconciled by the BFDUp gate +
            # the 09-05 auto-heal path. This removes the silent None-IP defect
            # without redesigning the (still-open) U1 injection mechanism here.
            user_data_0 = self._build_node_user_data(0, None, None, intent)
            user_data_1 = self._build_node_user_data(1, None, None, intent)

            # Assemble the pair flow. provides= discipline: distinct per-node
            # names so taskflow has no MissingDependencies.
            flow = linear_flow.Flow("amphora-pair-bootstrap")
            flow.add(LoxiLBAllocateVIP(provides="loxilb_vip_port"))
            flow.add(
                LoxiLBComputeCreate(
                    name="compute-create-0",
                    provides="loxilb_server_0",
                    inject={
                        "idx": 0,
                        "user_data": user_data_0,
                        "scheduler_hints": {"group": sg_id},
                    },
                )
            )
            flow.add(
                LoxiLBComputeCreate(
                    name="compute-create-1",
                    provides="loxilb_server_1",
                    inject={
                        "idx": 1,
                        "user_data": user_data_1,
                        "scheduler_hints": {"group": sg_id},
                    },
                )
            )
            if vip_mode == "l2_aap":
                # Dual-AAP: the shared VIP on BOTH base ports (AAP does NOT
                # fence — safety rests on loxilb electing one MASTER, T-09-08).
                flow.add(
                    LoxiLBPlugVIPPort(
                        name="plug-vip-0",
                        rebind={"loxilb_server": "loxilb_server_0"},
                    )
                )
                flow.add(
                    LoxiLBPlugVIPPort(
                        name="plug-vip-1",
                        rebind={"loxilb_server": "loxilb_server_1"},
                    )
                )
            flow.add(
                LoxiLBHealthPoll(
                    name="health-poll-0",
                    api_client=self._api_client,
                    config=self._config,
                    rebind={"loxilb_server": "loxilb_server_0"},
                )
            )
            flow.add(
                LoxiLBHealthPoll(
                    name="health-poll-1",
                    api_client=self._api_client,
                    config=self._config,
                    rebind={"loxilb_server": "loxilb_server_1"},
                )
            )

            store = {
                "lb_id": intent.id,
                "image_tag": image_tag,
                "flavor_name": flavor_name,
                "vip_subnet_id": intent.vip_subnet_id,
                "availability_zone": availability_zone,
                # Per-LB topology gate for the two dual-AAP LoxiLBPlugVIPPort
                # tasks (plug-vip-0/1): this is the ACTIVE_STANDBY pair path, so
                # each per-node plug DEFERS the VIP/32 pin to the master-only
                # strategy hook (_pin_vip_on_master). Behavior is unchanged from
                # the prior CONF-driven gate — the topology SOURCE is now
                # explicit (per-LB store) instead of implicit (cloud-wide CONF).
                "loadbalancer_topology": "ACTIVE_STANDBY",
            }

            from octavia.common import base_taskflow as _btf

            engine = _btf.BaseTaskFlowEngine().taskflow_load(flow, store=store)
            engine.run()

            # 6a. U1/HA-AS-02 post-boot BFD peering: both nodes booted
            # --self-only (peer IP unknowable pre-boot). Now that both VMs are
            # up and their IPs are known, POST a peer BFD session to EACH node so
            # the in-guest cluster module starts BFD, elects a MASTER, and drives
            # VIP failover. Best-effort — degrade rather than abort.
            self._establish_bfd_peering(conn, intent.id, intent)

            # 6b. xSync-ready gate (bounded, best-effort — D-02). Resolve the VM
            # mgmt IP(s) and gate on BFDUp; degrade rather than hang/raise.
            try:
                vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, intent.id)
            except Exception:
                vm_ip = None
            if vm_ip:
                self._wait_bfd_up(vm_ip, intent.id)

            # 6b'. HA-AS-06: verify a single BFD MASTER was actually elected;
            # reboot the pair + re-POST BFD to recover the intermittent OSS-VM
            # initial-BFD-POST-drop (as-bfd-onenode-drops-initial-post) that
            # otherwise leaves both nodes NOT_DEFINED so 6c has no MASTER to pin
            # the VIP on and the LB black-holes. Best-effort, bounded by
            # [loxilb] bfd_master_reboot_attempts.
            self._ensure_bfd_master(conn, intent.id, intent)

            # 6c. B3 (debug: as-vip-arp-master-only-pin): pin the VIP/32 on
            # the elected MASTER's data NIC ONLY (and remove it from the
            # BACKUP). The prior static dual-pin black-holed the VIP under
            # OVN by ARP-resolving it to the BACKUP. Best-effort.
            self._pin_vip_on_master(conn, intent.id, intent)

            # 7. dual idempotent DB-replay onto BOTH nodes (HA-AS-03 / A6).
            self._replay_tree_onto_node(intent, intent)

        except Exception:
            # D-15: ONE canonical ERROR push per failure (no double-push).
            LOG.error(
                "loxilb:amphora pair_bootstrap failed for lb=%s; pushing ERROR "
                "(D-15)",
                intent.id,
            )
            status_pusher.push_lb_status(
                intent.id, provisioning_status=lib_consts.ERROR
            )
            raise

    def _wait_bfd_up(self, vm_ip: str, lb_id: str | None = None, timeout_override: float | None = None) -> bool:
        """Poll GET /config/bfd/all for state==BFDUp (09-SPIKE xSync gate).

        Returns True once any BFD session reports ``BFDUp`` within
        ``vm_boot_timeout``; returns False (best-effort degrade, D-02) when the
        bound elapses without BFDUp — it NEVER hangs and NEVER raises. cistate
        ``.sync`` is null when idle (09-SPIKE), so the BFD session state is the
        real readiness signal.

        WR-07: ``lb_id`` (when supplied by the caller) is set as the timeout
        exception's ``resource_id`` so log aggregators filtering by LB UUID can
        correlate BFD-timeout events, and is included in the degrade warning.
        """
        # timeout_override lets the auto-heal path bound the BFD wait FAR below
        # vm_boot_timeout: failover_pair runs synchronously on the single-
        # threaded HeartbeatService loop, so a full-vm_boot_timeout spin here
        # blocks every subsequent detection cycle (debug round2-autoheal-
        # latency). The wait already degrades best-effort on timeout, so a
        # shorter bound is safe.
        timeout = (
            timeout_override
            if timeout_override is not None
            else getattr(self._config, "vm_boot_timeout", 600)
        )
        interval = getattr(self._config, "health_poll_interval", 5)
        probe_client = self._single_target_client(vm_ip)

        @retry(
            stop=stop_after_delay(timeout),
            wait=wait_fixed(interval),
            reraise=True,
        )
        def _poll():
            resp = probe_client.get(
                loxilb_constants.API_PATHS["bfd_all"]
            ) or {}
            # GET /config/bfd/all wraps the BfdGetEntry list under "Attr" (live-
            # confirmed: {"Attr":[{...,"state":"BFDUp"}]}), the same envelope as
            # get_cistate/get_endpoints. The prior bfdAttr/attr keys NEVER matched,
            # so this poll spun the full timeout even with BFD up — kept as
            # lowercase fallbacks for forward-compat across loxilb builds.
            entries = (
                resp.get("Attr")
                or resp.get("bfdAttr")
                or resp.get("attr")
                or []
            )
            for entry in entries:
                if isinstance(entry, dict) and entry.get("state") == "BFDUp":
                    return True
            raise exceptions.LoxiLBTimeoutException(
                endpoint=str(vm_ip),
                timeout_value=timeout,
                operation=f"BFDUp gate for loadbalancer {lb_id}",
            )

        try:
            return bool(_poll())
        except Exception:
            # Bounded fallback (D-02): VIP-continuity proven, conntrack-sync
            # best-effort. Degrade — do not hang, do not fail the bootstrap.
            LOG.warning(
                "loxilb:amphora BFDUp xSync gate timed out for %s (lb=%s); "
                "degrading to best-effort (VIP-continuity proven, conntrack-sync "
                "best-effort, D-02)",
                vm_ip,
                lb_id,
            )
            return False

    def _single_target_client(self, vm_ip: str) -> LoxiLBAPIClient:
        """A LoxiLBAPIClient pinned to ONE node's API endpoint (never round-robin).

        Per-node config (BFD peering, the BFDUp gate) must address a SPECIFIC
        node, not the round-robin cluster endpoint list — mirror the cistate
        poller's single-target discipline (FR-HA-01).
        """
        scheme = "https" if getattr(self._config, "api_use_ssl", False) else "http"
        port = getattr(self._config, "api_port", 11111) or 11111
        # CR-01: scope endpoints at construction so the connect-time GET /version
        # targets THIS node — NOT the default localhost:11111 (which is refused on
        # an amphora_style worker and drove a tenacity retry storm that starved
        # the heartbeat / auto-heal, blowing the round-2 rebuild past its ceiling).
        return LoxiLBAPIClient(
            config=self._config,
            endpoints_override=[f"{scheme}://{vm_ip}:{port}"],
        )

    def _node_cistate_role(self, api_ip):
        """Return the cistate HA role ("MASTER"/"BACKUP"/...) for ONE node.

        Polls the node's NODE-LOCAL cistate over a single-target client (never
        round-robin — FR-HA-01). The cistate ``Attr`` list carries one entry per
        instance with a ``state`` field; the instance the cluster module elected
        reports ``MASTER``. Returns None on any error (treated as "unknown role"
        so the caller degrades rather than mis-pinning).
        """
        try:
            client = self._single_target_client(api_ip)
            entries = client.get_cistate() or []
        except Exception as exc:
            LOG.warning(
                "loxilb:amphora master-pin cistate poll failed node=%s: %s "
                "(treating role as unknown)",
                api_ip,
                exc,
            )
            return None
        for entry in entries:
            if isinstance(entry, dict) and entry.get("state") == "MASTER":
                return "MASTER"
        # No MASTER reported by this node -> report the first state we saw (or
        # None when the list is empty) so the caller can distinguish BACKUP from
        # an unreachable/empty node.
        for entry in entries:
            if isinstance(entry, dict) and entry.get("state"):
                return entry["state"]
        return None

    def _single_master_among(self, conn, lb_id, intent):
        """Return (master_api_ip_or_None, nodes) for the A/S pair RIGHT NOW.

        master is the single elected MASTER's mgmt IP, or None when 0 or >1
        nodes report MASTER (not-yet-elected / split-brain). Mirrors the
        election check in _pin_vip_on_master. NEVER raises.
        """
        try:
            nodes = self._resolve_pair_node_ips(conn, lb_id, intent)
        except Exception as exc:
            LOG.debug(
                "loxilb:amphora bfd-recover lb=%s node resolve degraded: %s",
                lb_id,
                exc,
            )
            return None, []
        roles = {
            n["api_ip"]: self._node_cistate_role(n["api_ip"]) for n in nodes
        }
        masters = [ip for ip, r in roles.items() if r == "MASTER"]
        return (masters[0] if len(masters) == 1 else None), nodes

    def _ensure_bfd_master(self, conn: Any, lb_id: str, intent: Any) -> bool:
        """Verify a single BFD MASTER was elected; reboot+re-POST to recover.

        HA-AS-06 (root cause as-bfd-onenode-drops-initial-post, proven live
        2026-06-25 lb=66387d0a): the OSS LoxiLB VM intermittently DROPS a node's
        initial BFD POST on FIRST boot, so the in-guest cluster never elects a
        MASTER — both nodes report NOT_DEFINED. _pin_vip_on_master then correctly
        refuses to pin (skip-rather-than-guess, B3) and the VIP black-holes. A
        bare BFD re-POST does NOT recover it; a node REBOOT (fresh boot) does.

        Polls for a single MASTER; if none, HARD-reboots BOTH nodes, waits them
        back to ACTIVE, re-POSTs BFD (_establish_bfd_peering), re-gates on BFDUp,
        and re-checks — up to [loxilb] bfd_master_reboot_attempts times. There is
        no live traffic during create, so rebooting the whole pair is safe.

        Best-effort: returns True once a single MASTER exists, False after
        exhausting attempts (the existing degrade path + heartbeat role hook then
        reconcile the pin once a MASTER appears). NEVER raises.
        """
        attempts = getattr(self._config, "bfd_master_reboot_attempts", 2) or 0

        master, nodes = self._single_master_among(conn, lb_id, intent)
        if master:
            return True

        boot_timeout = getattr(self._config, "vm_boot_timeout", 600) or 600
        for attempt in range(1, attempts + 1):
            if len(nodes) < 2:
                LOG.warning(
                    "loxilb:amphora bfd-recover lb=%s resolved %d/2 nodes; "
                    "cannot reboot-recover (degrade)",
                    lb_id,
                    len(nodes),
                )
                return False
            LOG.warning(
                "loxilb:amphora bfd-recover lb=%s no MASTER elected "
                "(as-bfd-onenode-drops-initial-post); HARD-reboot attempt "
                "%d/%d on both nodes + BFD re-POST",
                lb_id,
                attempt,
                attempts,
            )
            sids = [
                getattr(n.get("server"), "id", None)
                for n in nodes
                if n.get("server") is not None
            ]
            for sid in sids:
                if not sid:
                    continue
                try:
                    conn.compute.reboot_server(sid, "HARD")
                except Exception as exc:
                    LOG.warning(
                        "loxilb:amphora bfd-recover lb=%s reboot of %s failed: "
                        "%s (continuing)",
                        lb_id,
                        sid,
                        exc,
                    )
            for sid in sids:
                if not sid:
                    continue
                try:
                    conn.compute.wait_for_server(
                        conn.compute.get_server(sid), wait=boot_timeout
                    )
                except Exception as exc:
                    LOG.warning(
                        "loxilb:amphora bfd-recover lb=%s wait-for-server %s "
                        "after reboot degraded: %s",
                        lb_id,
                        sid,
                        exc,
                    )
            try:
                self._establish_bfd_peering(conn, lb_id, intent)
            except Exception as exc:
                LOG.warning(
                    "loxilb:amphora bfd-recover lb=%s BFD re-POST failed: %s",
                    lb_id,
                    exc,
                )
            try:
                vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, lb_id)
            except Exception:
                vm_ip = None
            if vm_ip:
                self._wait_bfd_up(vm_ip, lb_id)

            master, nodes = self._single_master_among(conn, lb_id, intent)
            if master:
                LOG.info(
                    "loxilb:amphora bfd-recover lb=%s MASTER %s elected after "
                    "reboot attempt %d/%d",
                    lb_id,
                    master,
                    attempt,
                    attempts,
                )
                return True

        LOG.warning(
            "loxilb:amphora bfd-recover lb=%s still no single MASTER after %d "
            "reboot attempt(s) — degrading (heartbeat role hook reconciles the "
            "VIP pin once a MASTER appears)",
            lb_id,
            attempts,
        )
        return False

    def _pin_vip_on_master(self, conn: Any, lb_id: str, intent: Any) -> None:
        """Pin the A/S VIP/32 on the elected MASTER's data NIC ONLY (B3).

        Root cause (debug: as-vip-arp-master-only-pin, proven live LB 52582fa7):
        the driver statically pinned the VIP/32 on ``ens7`` of BOTH A/S nodes, so
        OVN non-deterministically ARP-resolved the VIP to ONE node (observed: the
        BACKUP) and the VIP black-holed BEFORE any failover. loxilb's native HA
        only adds the VIP to ``lo`` + one-shot GARP and passes ARP to the kernel,
        so under OVN the VIP must sit on EXACTLY ONE node's data-NIC kernel
        address — the elected MASTER — and MOVE on failover.

        Design A (single-owner static pin):
          1. resolve both node mgmt IPs (``_resolve_pair_node_ips``);
          2. poll each node's NODE-LOCAL cistate to find the MASTER — election is
             NOT index-deterministic (09-SPIKE), so NEVER assume node 0;
          3. on the MASTER: ``configure_vip(ens7, vip)`` (POST /32);
          4. on every non-master node: ``remove_ip_address(ens7, vip, "32")``
             (DELETE) so the VIP is ABSENT everywhere except the MASTER;
          5. DEGRADE (pin nothing) when no single MASTER is resolvable — a guess
             could pin the VIP on the wrong node and re-create the black hole
             (mirrors the skip-rather-than-guess discipline, CR-03/WR-09).

        Best-effort + idempotent: a per-node API failure is logged, not raised
        (heartbeat / the next role-change hook reconciles). Safe to call at
        ``pair_bootstrap`` (after BFD election) and on every failover / role
        change — re-running ADDs the VIP to the new master and REMOVEs it from
        the others.

        Wired by ``pair_bootstrap`` / ``failover_pair`` / the heartbeat role
        hook. The SINGLE / l2_aap single-node static pin
        (``_configure_vip_nic_inguest``) is unchanged: a single node never elects
        MASTER, so loxilb won't self-advertise and the static pin is correct.
        """
        vip = getattr(intent, "vip_address", None)
        if not vip:
            LOG.warning(
                "loxilb:amphora master-pin lb=%s has no vip_address; skipping",
                lb_id,
            )
            return

        nodes = self._resolve_pair_node_ips(conn, lb_id, intent)
        if not nodes:
            LOG.warning(
                "loxilb:amphora master-pin lb=%s resolved 0 nodes; skipping "
                "(degrade — VIP pin reconciled on the next role hook)",
                lb_id,
            )
            return

        # Determine each node's role, then identify the SINGLE MASTER.
        roles = {node["api_ip"]: self._node_cistate_role(node["api_ip"]) for node in nodes}
        masters = [ip for ip, role in roles.items() if role == "MASTER"]

        if len(masters) != 1:
            # 0 masters (ambiguous / not yet elected) or >1 (split brain):
            # refuse to guess — pinning the VIP on the wrong node re-creates the
            # black hole. Pin nothing; degrade. The next heartbeat role hook /
            # the BFDUp gate reconciles once a single MASTER exists.
            LOG.warning(
                "loxilb:amphora master-pin lb=%s found %d MASTER(s) among %s; "
                "NOT pinning the VIP (skip-rather-than-guess, B3). Roles=%s",
                lb_id,
                len(masters),
                [n["api_ip"] for n in nodes],
                roles,
            )
            return

        master_ip = masters[0]
        port = getattr(self._config, "api_port", 11111) or 11111

        # Lazy import (mirrors loxilb_network_tasks): avoids an import cycle and
        # resolves the patched LoxiLBNetworkConfigurator under test.
        from octavia_loxilb_driver.common import loxilb_network_config

        # MASTER: POST the VIP/32 onto the data NIC.
        try:
            master_cfg = loxilb_network_config.LoxiLBNetworkConfigurator(
                master_ip, api_port=port
            )
            master_cfg.configure_vip(DEFAULT_DATA_INTERFACE, vip)
            LOG.info(
                "loxilb:amphora master-pin lb=%s pinned VIP %s/32 on MASTER "
                "%s %s (B3 single-owner)",
                lb_id,
                vip,
                master_ip,
                DEFAULT_DATA_INTERFACE,
            )
        except Exception as exc:
            LOG.warning(
                "loxilb:amphora master-pin lb=%s configure_vip on MASTER %s "
                "failed: %s (best-effort — reconciled on next role hook)",
                lb_id,
                master_ip,
                exc,
            )

        # Every NON-master node: DELETE the VIP/32 so it is ABSENT there (this is
        # the regression fix — the old code left the VIP on BOTH nodes).
        for node in nodes:
            ip = node["api_ip"]
            if ip == master_ip:
                continue
            try:
                cfg = loxilb_network_config.LoxiLBNetworkConfigurator(
                    ip, api_port=port
                )
                cfg.remove_ip_address(DEFAULT_DATA_INTERFACE, vip, "32")
                LOG.info(
                    "loxilb:amphora master-pin lb=%s removed VIP %s/32 from "
                    "non-master %s %s (B3)",
                    lb_id,
                    vip,
                    ip,
                    DEFAULT_DATA_INTERFACE,
                )
            except Exception as exc:
                LOG.warning(
                    "loxilb:amphora master-pin lb=%s remove_ip_address on "
                    "non-master %s failed: %s (best-effort)",
                    lb_id,
                    ip,
                    exc,
                )

    def reconcile_master_vip_pin(self, lb_id: str, vip: str) -> None:
        """Idempotently converge the A/S VIP onto the CURRENT master's data NIC.

        B3 chained-failover closure: ``_pin_vip_on_master`` runs only inside
        ``pair_bootstrap`` / ``failover_pair`` (once each). But the elected MASTER
        can change AFTER those ran — a re-election, or the auto-heal-rebuilt node
        winning MASTER on rejoin — and nothing re-pins the VIP then. Across a
        CHAINED failover the VIP drifts onto BOTH nodes (the killed master's pin
        plus the new master's) -> OVN ARP ambiguity -> black hole (the original
        B3 bug, re-armed). The HeartbeatService role hook calls this EVERY cycle
        for an amphora_style A/S pair so the single-owner invariant is
        continuously reconciled regardless of election churn.

        Idempotent + best-effort: ``_pin_vip_on_master`` re-asserts the VIP on the
        current master and removes it from every non-master; a steady state is a
        cheap re-POST + a no-op DELETE. Degrades (pins nothing) on 0/>1 MASTER.
        NEVER raises — the heartbeat cycle must not be disturbed.
        """
        if not vip:
            return
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
        except Exception:
            return
        # Minimal carrier: _pin_vip_on_master reads vip_address; _resolve_pair_
        # node_ips reads vip_subnet_id only when bfd_peer_network=='vip' (the
        # mgmt default does not need it). lb_id carries identity.
        carrier = types.SimpleNamespace(
            id=lb_id, vip_address=vip, vip_subnet_id=None
        )
        try:
            self._pin_vip_on_master(conn, lb_id, carrier)
        except Exception as exc:
            LOG.debug(
                "loxilb:amphora reconcile_master_vip_pin lb=%s degraded: %s",
                lb_id,
                exc,
            )

    def _resolve_pair_node_ips(self, conn, lb_id, intent):
        """Resolve (api_ip, peer_ip) for BOTH A/S pair nodes (HA-AS-02 / U1).

        ``api_ip`` is always the management IP (lb-mgmt-net) — the worker reaches
        each node's REST API there to POST the BFD config. ``peer_ip`` is the IP
        the BFD session itself runs over, selected by ``[loxilb] bfd_peer_network``
        ('mgmt' default, or 'vip' = each node's fixed IP on the VIP/tenant data
        net), falling back to the mgmt IP when the selected-net IP is
        unresolvable. Returns a list of ``{"server", "api_ip", "peer_ip"}`` (one
        per live node), or fewer than 2 entries when the pair isn't fully
        resolvable — the caller treats that as "skip peering, degrade".
        """
        servers = openstack_sdk_utils.list_loxilb_servers_for_lb(conn, lb_id)
        mgmt_ref = getattr(self._config, "mgmt_network_id", None)
        peer_net = getattr(self._config, "bfd_peer_network", "mgmt")
        vip_net_name = None
        if peer_net == "vip":
            vip_net_name = openstack_sdk_utils.get_network_name_for_subnet(
                conn, getattr(intent, "vip_subnet_id", None)
            )

        nodes = []
        for srv in servers:
            api_ip = openstack_sdk_utils.get_server_fixed_ip_on_network(
                conn, srv, mgmt_ref
            ) or openstack_sdk_utils.get_server_ip(srv)
            if peer_net == "vip" and vip_net_name:
                peer_ip = (
                    openstack_sdk_utils.get_server_fixed_ip_on_network(
                        conn, srv, vip_net_name
                    )
                    or api_ip
                )
            else:
                peer_ip = api_ip
            if api_ip and peer_ip:
                nodes.append(
                    {"server": srv, "api_ip": api_ip, "peer_ip": peer_ip}
                )
        return nodes

    def _resolve_pair_node_endpoints(self, conn, lb_id, intent):
        """Resolve REST endpoint URLs for ALL A/S pair nodes (DEF-12-01 r2).

        Reuses the name-match enumeration ``_resolve_pair_node_ips`` (the same
        path ``_vm_api_client``/BFD peering rely on) so the master/health probe
        is ORDER-INDEPENDENT — it no longer trusts the single, arbitrary
        ``get_loxilb_server_ip`` (``server[0]``) result that flaked when the
        BACKUP happened to sort first.

        Returns a deduped list of ``f"{scheme}://{ip}:{port}"`` for every
        resolvable pair node. Falls back to the single legacy
        ``get_loxilb_server_ip`` lookup (preserving the SINGLE-VM /
        partially-resolvable path) only when the enumeration yields zero IPs.
        Returns ``[]`` when no IP is resolvable anywhere. NEVER raises.
        """
        scheme = "https" if getattr(self._config, "api_use_ssl", False) else "http"
        port = getattr(self._config, "api_port", 11111) or 11111

        ips = []
        try:
            for node in self._resolve_pair_node_ips(conn, lb_id, intent):
                api_ip = node.get("api_ip") if isinstance(node, dict) else None
                if api_ip and api_ip not in ips:
                    ips.append(api_ip)
        except Exception as exc:
            LOG.debug(
                "loxilb:amphora pair-node enumeration lb=%s degraded: %s",
                lb_id,
                exc,
            )

        if not ips:
            # SINGLE-VM / partially-resolvable fallback — never regress to zero
            # endpoints when at least one IP is resolvable.
            try:
                vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, lb_id)
            except Exception:
                vm_ip = None
            if vm_ip:
                ips.append(vm_ip)

        return [f"{scheme}://{ip}:{port}" for ip in ips]

    def _establish_bfd_peering(self, conn: Any, lb_id: str, intent: Any) -> int:
        """POST a peer BFD session to EACH A/S node post-boot (HA-AS-02 / U1).

        Both nodes boot ``--self``-only (the peer IP is unknowable pre-boot —
        the chicken-and-egg the prior code left unsolved). Once both VMs are up
        and their IPs known, POST /config/bfd to EACH node (the OTHER node as
        ``remoteIp``, itself as ``sourceIp``) so the in-guest cluster module
        starts the BFD session, elects a MASTER, and drives VIP failover — the
        same internal path ``--cluster`` would have taken, but with the real
        per-node IPs that only exist post-boot.

        Best-effort + idempotent: a per-node POST failure is logged, not raised
        (the BFDUp gate + 09-05 auto-heal reconcile). Returns the count of nodes
        successfully peered.
        """
        nodes = self._resolve_pair_node_ips(conn, lb_id, intent)
        if len(nodes) < 2:
            LOG.warning(
                "loxilb:amphora BFD peering lb=%s resolved only %d/2 nodes; "
                "skipping peering (degrade — BFDUp gate will time out, D-02)",
                lb_id,
                len(nodes),
            )
            return 0

        interval = getattr(self._config, "bfd_interval", None)
        retry_count = getattr(self._config, "bfd_retry", None)
        peered = 0
        for i, node in enumerate(nodes[:2]):
            peer = nodes[1 - i]
            try:
                client = self._single_target_client(node["api_ip"])
                client.post_bfd_session(
                    remote_ip=peer["peer_ip"],
                    source_ip=node["peer_ip"],
                    interval=interval,
                    retry_count=retry_count,
                )
                peered += 1
                LOG.info(
                    "loxilb:amphora BFD peering lb=%s node api=%s peered "
                    "(self=%s <-> peer=%s)",
                    lb_id,
                    node["api_ip"],
                    node["peer_ip"],
                    peer["peer_ip"],
                )
            except Exception as exc:
                LOG.warning(
                    "loxilb:amphora BFD peering POST failed lb=%s node api=%s "
                    "(self=%s peer=%s): %s (best-effort — continuing)",
                    lb_id,
                    node["api_ip"],
                    node["peer_ip"],
                    peer["peer_ip"],
                    exc,
                )
        return peered

    def _teardown_bfd_peering(self, conn: Any, lb_id: str, intent: Any) -> None:
        """DELETE each node's BFD session before the pair is destroyed (U1).

        Symmetric to :meth:`_establish_bfd_peering`; wholly best-effort — a node
        already gone simply errors and is skipped. Clears the peer session so a
        re-created LB on a recycled IP never inherits a stale remote.
        """
        nodes = self._resolve_pair_node_ips(conn, lb_id, intent)
        for i, node in enumerate(nodes):
            peer = nodes[(i + 1) % len(nodes)] if len(nodes) > 1 else None
            if peer is None:
                continue
            try:
                client = self._single_target_client(node["api_ip"])
                client.delete_bfd_session(remote_ip=peer["peer_ip"])
            except Exception as exc:
                LOG.debug(
                    "loxilb:amphora BFD teardown DELETE skipped lb=%s node=%s: "
                    "%s",
                    lb_id,
                    node["api_ip"],
                    exc,
                )

    def _replay_tree_onto_node(self, intent: Any, provider_lb: Any) -> None:
        """Replay the LB tree onto a node's loxilb via _vm_api_client(intent).

        Idempotent (rule key = VIP:port:proto, MEMORY:loxilb-rule-key-excludes-
        name) so calling it once per node — or twice onto the same node — is
        safe (A6). REUSES the proven failover replay shape (:647-666): rebind all
        four sub-drivers' ``.api_client`` to the per-node VM endpoint (keyed on
        the ``intent`` FLAT id, NOT provider_lb — provider_lb exposes
        loadbalancer_id and would fall back to localhost), then iterate
        ``provider_lb.listeners`` calling each sub-driver with its create-path
        arity.
        """
        from octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks import (
            _hm_members,
            _hm_service_proto,
            _vm_api_client,
        )

        vm_client = _vm_api_client(intent)

        # WR-01: the sub-drivers are shared singletons on this strategy. Rebinding
        # their .api_client to the per-node VM endpoint for the replay must be
        # REVERTED afterwards — otherwise every subsequent non-failover op
        # (member add, pool update, ...) keeps targeting this one VM's IP instead
        # of the configured cluster endpoint until the next replay/process
        # restart. Save the originals and restore them in a finally block.
        replay_drivers = (
            self.listener_driver,
            self.pool_driver,
            self.member_driver,
            self.healthmonitor_driver,
        )
        original_clients = {d: d.api_client for d in replay_drivers}
        try:
            for d in replay_drivers:
                d.api_client = vm_client

            for listener in provider_lb.listeners:
                self.listener_driver.create(listener, provider_lb)
                pool = getattr(listener, "default_pool", None)
                if pool is not None:
                    self.pool_driver.create(
                        pool,
                        listener_metadata=listener,
                        loadbalancer_metadata=provider_lb,
                    )
                    for member in getattr(pool, "members", []) or []:
                        self.member_driver.create(member, pool, provider_lb)
                    hm = getattr(pool, "healthmonitor", None)
                    if hm is not None:
                        self.healthmonitor_driver.create(
                            hm,
                            members=_hm_members(pool),
                            service_proto=_hm_service_proto(pool),
                        )
        finally:
            for d, client in original_clients.items():
                d.api_client = client

    def pair_teardown(
        self,
        intent: LoadBalancer,
        cascade: bool,
        deallocate_vip: bool = True,
    ) -> None:
        """Delete BOTH A/S VMs + shared VIP + anti-affinity group (HA-AS-03).

        Mirrors ``teardown():290-340`` but pair-aware:
          * schedule LoxiLBComputeDelete for BOTH VM ids (the single-name
            ``loxilb-{lb_id}`` matcher deletes every matching server, so one
            delete-by-name task per node keeps the flow shape symmetric).
          * deallocate the shared VIP ONCE (only when deallocate_vip — the 09-05
            failover_pair path passes False to PRESERVE the shared VIP).
          * delete the anti-affinity server group AFTER both VMs are gone
            (Pitfall 3 — Nova refuses to delete a group with live members).

        Best-effort: errors are logged, never pushed as ERROR (deletion is
        considered complete even on partial failure).
        """
        conn = None
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
        except Exception:
            LOG.warning(
                "loxilb:amphora pair_teardown could not open SDK connection for "
                "lb=%s; server-group cleanup may be skipped",
                intent.id,
            )

        # U1/HA-AS-02: clear each node's BFD session BEFORE the VMs are deleted
        # (best-effort) so a re-created LB on a recycled IP never inherits a
        # stale remote. Must run while the VMs are still reachable.
        if conn is not None:
            try:
                self._teardown_bfd_peering(conn, intent.id, intent)
            except Exception:
                LOG.debug(
                    "loxilb:amphora pair_teardown BFD cleanup skipped lb=%s",
                    intent.id,
                )

        try:
            flow = linear_flow.Flow("amphora-pair-teardown")
            # one delete task per node (symmetric pair shape; both resolve the
            # loxilb-{lb_id} name and delete the matching VM(s) + driver ports).
            flow.add(LoxiLBComputeDelete(name="compute-delete-0"))
            flow.add(LoxiLBComputeDelete(name="compute-delete-1"))
            if deallocate_vip:
                flow.add(LoxiLBDeallocateVIP())

            store = {
                "lb_id": intent.id,
                "vip_port_id": intent.vip_port_id,
            }

            from octavia.common import base_taskflow as _btf

            engine = _btf.BaseTaskFlowEngine().taskflow_load(flow, store=store)
            engine.run()

        except Exception:
            LOG.error(
                "loxilb:amphora pair_teardown VM/VIP delete failed for lb=%s "
                "(best-effort; not retried)",
                intent.id,
            )

        # Pitfall 3: delete the anti-affinity server group AFTER both VM deletes.
        if conn is not None:
            try:
                sg = openstack_sdk_utils.get_server_group_for_lb(conn, intent.id)
                if sg is not None:
                    openstack_sdk_utils.delete_server_group(
                        conn, getattr(sg, "id", sg)
                    )
                    LOG.info(
                        "loxilb:amphora pair_teardown deleted anti-affinity "
                        "group for lb=%s",
                        intent.id,
                    )
            except Exception:
                LOG.warning(
                    "loxilb:amphora pair_teardown server-group cleanup failed "
                    "for lb=%s (best-effort)",
                    intent.id,
                )

    def heartbeat(self, intent: LoadBalancer) -> str:
        """Probe the LoxiLB VM for *intent*; return operating_status (RUNTIME-09).

        CRITICAL (W3 fix / thread safety): constructs a FRESH LoxiLBAPIClient
        instance per call pointed at the VM management IP.  The shared
        self._api_client.endpoints is NEVER mutated — it is used concurrently
        by other sub-driver calls in the cotyledon threading executor.

        NOTE: /netlox/v1/status/health does NOT exist in the vendored LoxiLB
        swagger (3rdparty/loxilb/api/swagger.yml, A2). health_check() uses
        GET /netlox/v1/version as the liveness signal. Flagged for LoxiLB
        team review (A2).

        D-11: heartbeat returns only the operating_status string; it does NOT
        call push_lb_status with a non-None provisioning_status. The
        HeartbeatService caller is responsible for the actual status push.

        Args:
            intent: The LoadBalancer intent to probe.

        Returns:
            str: lib_consts.ONLINE if VM is alive, lib_consts.OFFLINE otherwise.
        """
        conn = openstack_sdk_utils.get_sdk_connection()
        try:
            # CR-04 fix: remove the redundant get_loxilb_server_by_lb_id call.
            # get_loxilb_server_ip internally calls get_loxilb_server_by_lb_id,
            # so the prior code made two Nova list/search calls per heartbeat
            # cycle (TOCTOU: the two calls could return different servers).
            # A single call to get_loxilb_server_ip is sufficient — it returns
            # None when the VM does not exist.
            vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, intent.id)
            if not vm_ip:
                LOG.warning(
                    "loxilb:amphora heartbeat no VM/IP found lb=%s; returning OFFLINE",
                    intent.id,
                )
                return str(lib_consts.OFFLINE)

            # W3 fix: construct a FRESH LoxiLBAPIClient targeted at the VM
            # management IP.  Do NOT mutate self._api_client.endpoints — it is
            # shared across concurrent sub-driver calls.
            # NOTE: /netlox/v1/status/health does not exist in swagger (A2);
            # health_check() probes GET /netlox/v1/version instead.
            scheme = "https" if getattr(self._config, "api_use_ssl", False) else "http"
            port = getattr(self._config, "api_port", 11111) or 11111
            vm_endpoint = f"{scheme}://{vm_ip}:{port}"
            probe_client = LoxiLBAPIClient(config=self._config)
            # Override endpoints post-construction to target only this VM's IP.
            # Thread-safe: probe_client is a fresh local instance, not shared.
            probe_client.endpoints = probe_client._parse_endpoints([vm_endpoint])

            alive = probe_client.health_check()
            return str(lib_consts.ONLINE if alive else lib_consts.OFFLINE)

        except Exception:
            LOG.warning(
                "loxilb:amphora heartbeat probe failed lb=%s", intent.id
            )
            return str(lib_consts.OFFLINE)

    def member_health(self, intent: Any) -> dict[str, Any]:
        """Return ``{endpoint_ip: currState}`` from the LB's loxilb VM (#42).

        Mirrors ``heartbeat`` thread-safety: resolves the LB's loxilb VM mgmt IP
        and builds a FRESH ``LoxiLBAPIClient`` per call (never mutates the shared
        ``self._api_client.endpoints``). GETs the loxilb endpoint table
        (``/config/endpoint/all``) and projects each ``EndPointGetEntry`` to
        ``{hostName_ip: currState}``. The ``hostName`` may be CIDR (``ip/32``);
        the IP portion is the dict key so HeartbeatService can match it against
        member ``endpoint_ip``.

        Returns ``{}`` on any failure (no VM, lookup error, API error) so
        HeartbeatService's per-member feedback degrades to a no-op rather than
        flipping members to ERROR spuriously.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
            vm_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, intent.id)
            if not vm_ip:
                return {}
            scheme = "https" if getattr(self._config, "api_use_ssl", False) else "http"
            port = getattr(self._config, "api_port", 11111) or 11111
            vm_endpoint = f"{scheme}://{vm_ip}:{port}"
            # CR-01: scope at construction (avoid the localhost:11111 version probe).
            probe_client = LoxiLBAPIClient(
                config=self._config, endpoints_override=[vm_endpoint]
            )

            endpoints = probe_client.get_endpoints()
            health: dict[str, Any] = {}
            for ep in endpoints or []:
                host = ep.get("hostName") if isinstance(ep, dict) else None
                state = ep.get("currState") if isinstance(ep, dict) else None
                if not host:
                    continue
                ip = host.split("/")[0]  # strip CIDR suffix if present
                # When multiple probes exist for one IP, treat ANY failing probe
                # as failing (nok/red wins over ok) so a broken monitor_port
                # probe surfaces even if another probe on the same IP is ok.
                existing = health.get(ip)
                if existing in ("nok", "red"):
                    continue
                health[ip] = state
            return health
        except Exception:
            LOG.warning(
                "loxilb:amphora member_health probe failed lb=%s",
                getattr(intent, "id", None),
            )
            return {}

    def list_live_lb_ids(self) -> set:
        """Return bare lb_ids for every live LoxiLB VM (#46).

        AmphoraStyle boots one VM per LB named ``loxilb-{lb_id}`` (see
        ``openstack_sdk_utils.get_loxilb_server_by_lb_id``). Listing those VMs
        yields the EXACT bare lb_id that ``heartbeat``/``member_health`` need for
        the per-LB mgmt-IP lookup — independent of whether an
        ``octavia_resource_type=='loadbalancer'`` mapping row was ever written
        (Bug #46: the empty-LB-then-add-listener flow writes none, so the
        mapping-store enumeration saw 0 LBs and per-member status never
        converged).

        Returns ``set()`` on any failure so HeartbeatService degrades to the
        mapping-store enumeration rather than crashing the cycle.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
            live_ids: set = openstack_sdk_utils.list_loxilb_server_lb_ids(conn)
            return live_ids
        except Exception:
            LOG.warning("loxilb:#46 list_live_lb_ids failed; returning empty set")
            return set()

    def failover(self, lb_id: str) -> None:
        """Tear down old LoxiLB VM and bootstrap a fresh replacement (AMPH-04).

        Implements the AMPH-04 / D-13 / D-14 / D-15 failover protocol:

        Step 1 (best-effort teardown): locate the existing VM via
        ``openstack_sdk_utils.get_loxilb_server_by_lb_id``. If found, call
        ``self.teardown(intent_stub, cascade=True)`` to remove the dead VM
        BEFORE booting a replacement.  Any exception is logged and execution
        continues — the old VM may already be gone.

        Step 2 (bootstrap fresh VM): load the LB from the Octavia DB via
        ``repo.LoadBalancerRepository().get(session, id=lb_id)``.  Build an
        intent from the ORM object using ``LoadBalancer.model_validate(lb)``
        (``from_attributes=True`` means the ORM object is passed directly —
        NOT ``lb.__dict__``).  Call ``self.bootstrap(intent)``.

        Step 3 (DB-replay child resources — B6 fix): iterate ``lb.listeners``
        and call the five sub-driver create methods to restore listener /
        pool / member / HM configuration.

        D-13: DB-replay from Octavia DB (authoritative).
        The mapping-store helper was rejected (B6): it lacks algorithm /
        protocol / member IPs / HM params — only Octavia DB has the full config.

        Pitfall 7: teardown MUST complete BEFORE bootstrap so that the new
        VM never simultaneously claims the VIP via AAP alongside the old one.

        D-15: any unhandled exception pushes ERROR status and re-raises so
        Octavia does not get stuck in PENDING.

        Args:
            lb_id: Octavia UUID of the load balancer to fail over.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()

            # WR-02 fix: load the LB from Octavia DB FIRST so that teardown
            # receives the real LoadBalancer intent (with vip_port_id and
            # vip_subnet_id populated), not a types.SimpleNamespace stub with
            # None fields.  Without this, LoxiLBDeallocateVIP.execute() received
            # vip_port_id=None and silently skipped VIP port deallocation,
            # leaving an orphaned Neutron port after every failover.
            #
            # DB import is lazy — octavia package not always installed at
            # driver import time (local dev env).
            # OPTION A (debug: failover-db-orm-field-mismatch): the repository
            # returns an Octavia *server* DB-ORM LoadBalancer whose field names
            # differ from the octavia-lib provider names the intent schema was
            # built against. Delegate the server->lib conversion to Octavia's own
            # ``db_loadbalancer_to_provider_loadbalancer`` (the SAME conversion the
            # create path uses), then build the intent via ``from_octavia``.
            #
            # Connection-leak fix (#40): context-manage the session so the
            # connection is ALWAYS returned to the pool (the bare ``get_session()``
            # here leaked a MySQL connection per failover, contributing to the live
            # nova-api "(1040, Too many connections)" exhaustion). The ORM->provider
            # conversion lazy-loads lb relationships, so it MUST run INSIDE the
            # with-block before the session closes (else DetachedInstanceError).
            from octavia.api.drivers import utils as driver_utils
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo

            with db_apis.get_session() as session:
                lb = repo.LoadBalancerRepository().get(session, id=lb_id)
                if lb is None:
                    LOG.error(
                        "loxilb:amphora failover lb=%s not found in DB; pushing ERROR",
                        lb_id,
                    )
                    status_pusher.push_lb_status(
                        lb_id, provisioning_status=lib_consts.ERROR
                    )
                    return
                provider_lb = driver_utils.db_loadbalancer_to_provider_loadbalancer(
                    lb
                )
            intent = LoadBalancer.from_octavia(provider_lb)

            # Step 1: best-effort teardown of dead VM (Pitfall 7 — before
            # bootstrap). Uses real intent so vip_port_id is populated.
            try:
                old_server = openstack_sdk_utils.get_loxilb_server_by_lb_id(
                    conn, lb_id
                )
                if old_server:
                    # FAILOVER (debug: failover-db-orm-field-mismatch cascade
                    # #1): tear down ONLY the dead VM — PRESERVE the
                    # Octavia-owned VIP port. The LB is not being deleted; the
                    # fresh VM re-uses the SAME ``octavia-lb-{lb_id}`` port,
                    # which bootstrap's LoxiLBAllocateVIP RETRIEVES (it does not
                    # create one) and re-plugs via AAP. Deallocating it here made
                    # bootstrap fail "Could not find VIP port" — live 2026-06-04.
                    self.teardown(intent, cascade=True, deallocate_vip=False)
            except Exception as step1_exc:
                LOG.warning(
                    "loxilb:amphora failover step1 teardown failed lb=%s: %s",
                    lb_id,
                    step1_exc,
                )
                # Continue — the old VM may already be dead.

            # Step 2: bootstrap fresh VM.
            try:
                self.bootstrap(intent)
            except Exception as boot_exc:
                LOG.error(
                    "loxilb:amphora failover bootstrap failed lb=%s: %s",
                    lb_id,
                    boot_exc,
                )
                # WR-03 fix: do NOT push ERROR here — bootstrap() already pushes
                # ERROR in its outer except handler (D-15).  The prior double-push
                # caused up to three ERROR pushes per health-poll-timeout failover:
                # (1) LoxiLBHealthPoll [removed by CR-02], (2) bootstrap() outer,
                # (3) this block.
                return

            # Step 3 (DB-replay child resources — B6 fix): replay listener /
            # pool / member / HM configuration from the converted octavia-lib
            # ``provider_lb`` (OPTION A). D-13: DB-replay from Octavia DB
            # (authoritative). The mapping-store helper was rejected (B6) because
            # it stores only service_name/vip/port — lacking algorithm, protocol,
            # member IPs, HM.
            #
            # CRITICAL (debug: failover-db-orm-field-mismatch): iterate the
            # CONVERTED ``provider_lb`` children (octavia-lib field names:
            # ``default_pool``, ``healthmonitor``, member ``address``) and call
            # each sub-driver with its REAL signature — mirroring the create-path
            # worker tasks (loxilb_tasks.py):
            #   listener.create(listener, loadbalancer)
            #   pool.create(pool, listener_metadata=listener,
            #               loadbalancer_metadata=loadbalancer)
            #   member.create(member, pool, loadbalancer)
            #   healthmonitor.create(hm, members=<live members>,
            #                        service_proto=<collapsed L4 proto>)
            # The prior single-arg calls (listener_driver.create(listener)) were
            # wrong arity and would have raised TypeError on the live replay.
            #
            # CRITICAL (debug: failover-db-orm-field-mismatch cascade #2): in
            # amphora_style each LB runs its OWN loxilb inside the Nova VM, so
            # the sub-driver api_client MUST point at the FRESH VM's mgmt IP —
            # NOT the static [loxilb] api_endpoints (localhost:11111). The
            # create-path worker tasks rebind sub_driver.api_client =
            # _vm_api_client(loadbalancer) before every create (loxilb_tasks bug
            # #14); without it the replay hit localhost:11111 -> Connection
            # refused on create_listener and DB-replay failed (live 2026-06-04).
            # Rebind once here (the new VM id == provider_lb.id) and reuse.
            try:
                from octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks import (
                    _hm_members,
                    _hm_service_proto,
                    _vm_api_client,
                )

                # _vm_api_client resolves the VM by ``loadbalancer.id`` — the
                # octavia-lib provider ``LoadBalancer`` exposes ``loadbalancer_id``
                # (NOT ``id``), so passing provider_lb made the getattr(.,"id")
                # lookup return None -> silent fallback to the static
                # localhost:11111 client (live 2026-06-04: replay still hit
                # localhost, "sub-resource op targeting per-LB VM" never logged).
                # Pass ``intent`` — the from_octavia intent has a flat ``id``.
                vm_client = _vm_api_client(intent)

                # WR-08 (WR-01 half-fix): the sub-drivers are shared, long-lived
                # singletons on this strategy. Rebinding their .api_client to the
                # per-VM endpoint for the replay MUST be reverted afterwards —
                # otherwise every subsequent non-failover op (member add, pool
                # update, ...) keeps targeting THIS failed-over VM's mgmt IP until
                # process restart. Save the originals and restore in finally,
                # mirroring _replay_tree_onto_node.
                replay_drivers = (
                    self.listener_driver,
                    self.pool_driver,
                    self.member_driver,
                    self.healthmonitor_driver,
                )
                original_clients = {
                    d: d.api_client for d in replay_drivers
                }
                try:
                    for d in replay_drivers:
                        d.api_client = vm_client

                    for listener in provider_lb.listeners:
                        self.listener_driver.create(listener, provider_lb)
                        pool = getattr(listener, "default_pool", None)
                        if pool is not None:
                            self.pool_driver.create(
                                pool,
                                listener_metadata=listener,
                                loadbalancer_metadata=provider_lb,
                            )
                            for member in getattr(pool, "members", []) or []:
                                self.member_driver.create(
                                    member, pool, provider_lb
                                )
                            hm = getattr(pool, "healthmonitor", None)
                            if hm is not None:
                                self.healthmonitor_driver.create(
                                    hm,
                                    members=_hm_members(pool),
                                    service_proto=_hm_service_proto(pool),
                                )
                finally:
                    for d, client in original_clients.items():
                        d.api_client = client
            except Exception as replay_exc:
                LOG.error(
                    "loxilb:amphora failover DB-replay failed lb=%s: %s",
                    lb_id,
                    replay_exc,
                )
                status_pusher.push_lb_status(
                    lb_id, provisioning_status=lib_consts.ERROR
                )
                return

            # Step 4: terminal ACTIVE status (RUNTIME-10 / D-15).
            status_pusher.push_lb_status(
                lb_id,
                provisioning_status=lib_consts.ACTIVE,
                operating_status=lib_consts.ONLINE,
            )

        except Exception as outer_exc:
            # D-15: push ERROR on any unhandled exception, then re-raise so
            # Octavia does not get stuck in PENDING.
            LOG.error(
                "loxilb:amphora failover unhandled exception lb=%s: %s",
                lb_id,
                outer_exc,
            )
            status_pusher.push_lb_status(lb_id, provisioning_status=lib_consts.ERROR)
            raise

    # ------------------------------------------------------------------
    # Phase 9 — ACTIVE_STANDBY rebuild-dead-node failover (HA-AS-04).
    # DISTINCT from the single-VM failover():830 — that one tears down AND
    # rebuilds the (single) VM, which for an A/S pair would destroy the survivor
    # and cause a FULL outage. failover_pair rebuilds ONLY the dead node with
    # IDENTICAL HA identity and leaves the surviving MASTER serving traffic.
    # ------------------------------------------------------------------

    def _identify_dead_idx(self, intent):
        """Return the index (0/1) of the dead A/S node, or None if ambiguous.

        09-SPIKE: BFD election is NOT index-deterministic (self=1 won MASTER
        live), so the dead node is identified by ROLE/reachability — NEVER by
        assuming self=0 is master. The dead node is the index whose VM is
        unreachable or whose cistate does NOT report a healthy MASTER/BACKUP;
        the surviving MASTER is never picked.

        WR-09 (T-09-19) — SKIP RATHER THAN GUESS (mirrors CR-03): the MANUAL
        API-failover path (``failover_pair(lb_id)`` with ``dead_idx=None``)
        converges here. A best-effort default of ``1`` is an OUTAGE bug: if the
        SURVIVING node is stamped ``--self=1``, ``_teardown_dead_node`` would
        positively match idx==1 and DELETE THE SURVIVOR -> full outage. This
        method therefore returns ``None`` whenever it cannot POSITIVELY resolve a
        single unambiguous MASTER among the reachable nodes; ``failover_pair``
        treats ``None`` as "cannot identify" and SKIPS teardown/rebuild with a
        clear error rather than guessing an index. NEVER raises.

        DEF-12-01 (round 2): the probe is now ORDER-INDEPENDENT — it polls ALL
        pair node endpoints (via ``_resolve_pair_node_endpoints``) instead of the
        single, arbitrary ``get_loxilb_server_ip`` (``server[0]``) IP that flaked
        when the BACKUP sorted first and the real MASTER was never queried.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
        except Exception:
            conn = None
        endpoints = []
        try:
            endpoints = self._resolve_pair_node_endpoints(conn, intent.id, intent)
        except Exception:
            endpoints = []
        if not endpoints:
            # No reachable mgmt IP anywhere — ambiguous, refuse to guess (WR-09).
            return None

        # Poll EVERY pair node's cistate to learn which instance is MASTER.
        # NOTE (B5 follow-up): for the both-alive manual ``loadbalancer
        # failover`` API on a NATIVE-BFD pair this cistate ``instance`` parse is
        # still index-blind (both nodes report ``llb-inst0``). The auto-heal /
        # hard-kill path does NOT reach here — it resolves the dead idx from the
        # durable Nova-metadata stamp (``resolve_dead_pair_idx``) and calls
        # ``failover_pair(lb_id, dead_idx)`` with an explicit index.
        from octavia_loxilb_driver.ha import cistate_poller

        try:
            # CR-01: scope at construction (avoid the localhost:11111 version
            # probe). poll_cluster_roles probes EACH override endpoint
            # independently, so all pair nodes are queried order-independently.
            probe_client = LoxiLBAPIClient(
                config=self._config, endpoints_override=endpoints
            )
            roles = cistate_poller.poll_cluster_roles(probe_client)
        except Exception:
            roles = {}

        # Find the instance reporting MASTER; the OTHER index is the dead one.
        # cistate entries expose ``instance`` (the --self idx) and ``state``.
        master_idx = None
        try:
            for _url, instances in (roles or {}).items():
                for entry in (instances or {}).values():
                    if not isinstance(entry, dict):
                        continue
                    if entry.get("state") == "MASTER":
                        inst = entry.get("instance")
                        try:
                            master_idx = int(inst) if inst is not None else None
                        except (TypeError, ValueError):
                            master_idx = None
        except Exception:
            master_idx = None

        if master_idx in (0, 1):
            # The dead node is the one that is NOT the surviving MASTER.
            return 1 - master_idx
        # WR-09: no unambiguous single MASTER reported — refuse to guess an
        # index (a guess could target the survivor). Return None so
        # failover_pair SKIPS teardown/rebuild and surfaces a clear error.
        return None

    def _pair_cluster_healthy(self, intent: Any) -> bool:
        """Return True iff a reachable A/S node reports a healthy MASTER.

        failover_pair uses this to tell a HEALTHY pair (manual-failover no-op)
        from a genuinely degraded/unreachable cluster when ``_identify_dead_idx``
        returns None. A reachable node reporting ``state == MASTER`` means the
        VIP is being served and redundancy is intact — even when the native-BFD
        cistate ``instance`` field is index-blind (both nodes report
        ``llb-inst0``), which is exactly why ``_identify_dead_idx`` returns None
        for a both-alive manual ``loadbalancer_failover`` (DEF-12-01).

        Index-INDEPENDENT on purpose: it asks only "is a MASTER serving?", not
        "which index is it?" — so it stays True in the index-blind healthy case
        that defeats ``_identify_dead_idx``. NEVER raises; degrades to False
        (treated as not-healthy -> ERROR, the safe direction that never guesses
        a teardown target).

        DEF-12-01 (round 2): now ORDER-INDEPENDENT — probes ALL pair node
        endpoints (via ``_resolve_pair_node_endpoints``) and returns True if ANY
        node reports a serving MASTER. The prior single-node
        ``get_loxilb_server_ip`` (``server[0]``) probe wrongly returned False
        when the BACKUP sorted first and the real MASTER was never queried,
        ERROR'ing a fully-redundant pair.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()
        except Exception:
            return False
        try:
            endpoints = self._resolve_pair_node_endpoints(conn, intent.id, intent)
        except Exception:
            return False
        if not endpoints:
            return False

        from octavia_loxilb_driver.ha import cistate_poller

        try:
            # poll_cluster_roles probes EACH override endpoint independently, so
            # the MASTER is found regardless of pair-node return order.
            probe_client = LoxiLBAPIClient(
                config=self._config,
                endpoints_override=endpoints,
            )
            roles = cistate_poller.poll_cluster_roles(probe_client)
        except Exception:
            return False

        try:
            for _url, instances in (roles or {}).items():
                for entry in (instances or {}).values():
                    if isinstance(entry, dict) and entry.get("state") == "MASTER":
                        return True
        except Exception:
            return False
        return False

    def failover_pair(
        self, lb_id: str, dead_idx: int | None = None, bfd_timeout: float | None = None
    ) -> None:
        """Rebuild ONLY the dead A/S node with identical HA identity (HA-AS-04).

        DISTINCT from ``failover()``: BFD/keepalived already performs instant VIP
        PROMOTION on the survivor; this method restores REDUNDANCY by rebuilding
        the dead node and re-pairing it as BACKUP (nopreempt D-06) — it NEVER
        tears down the surviving MASTER. Both the auto-heal loop (HeartbeatService)
        and Octavia's ``loadbalancer_failover`` API converge here (Pitfall 5).

        Shape (09-RESEARCH "NEW failover-pair shape"):
          1. Load the LB ORM and REUSE the Option-A conversion
             (db_loadbalancer_to_provider_loadbalancer -> from_octavia) — NOT
             model_validate(lb) (raises ValidationError live).
          2. Identify the dead node: use ``dead_idx`` when passed (auto-heal);
             else cistate-poll and pick the index NOT reporting a healthy MASTER
             (09-SPIKE: election is not index-deterministic).
          3. Tear down ONLY the dead VM with ``deallocate_vip=False`` (preserve
             the shared VIP); do NOT disturb the survivor.
          4. Boot a fresh VM at the SAME ``--self=dead_idx`` with the survivor's
             mgmt IP as the ``--cluster`` peer (identical HA identity, Pitfall 6),
             into the SAME anti-affinity server group; nopreempt (D-06) so it
             rejoins as BACKUP.
          5. Ensure the shared VIP AAP is present on the new base port (l2_aap).
          6. DB-replay onto the NEW node ONLY (idempotent; REUSE
             ``_replay_tree_onto_node``).
          7. Gate on the xSync-ready signal (BFDUp; bounded fallback D-02).
          8. Push ACTIVE/ONLINE exactly once (single canonical push, D-15).

        D-15: any unhandled exception pushes ERROR once and re-raises.
        """
        try:
            conn = openstack_sdk_utils.get_sdk_connection()

            # 1. Load LB + Option-A conversion (REUSE failover() logic).
            # Connection-leak fix (#40): context-manage the session (bare
            # get_session() leaked a MySQL connection per auto-heal/failover). The
            # ORM->provider conversion lazy-loads relationships, so keep it INSIDE
            # the with-block before the session closes.
            from octavia.api.drivers import utils as driver_utils
            from octavia.db import api as db_apis
            from octavia.db import repositories as repo

            with db_apis.get_session() as session:
                lb = repo.LoadBalancerRepository().get(session, id=lb_id)
                if lb is None:
                    LOG.error(
                        "loxilb:amphora failover_pair lb=%s not found in DB; "
                        "pushing ERROR",
                        lb_id,
                    )
                    status_pusher.push_lb_status(
                        lb_id, provisioning_status=lib_consts.ERROR
                    )
                    return
                provider_lb = driver_utils.db_loadbalancer_to_provider_loadbalancer(
                    lb
                )
            intent = LoadBalancer.from_octavia(provider_lb)

            # 2. Identify the dead node (cistate-driven when not given).
            if dead_idx is None:
                dead_idx = self._identify_dead_idx(intent)
            # WR-09 (T-09-19): if the dead node could NOT be positively
            # identified, NEVER guess an index — a guess could tear down the
            # SURVIVOR (if it is stamped --self=that-index) -> full outage.
            # But "could not identify a dead node" has TWO distinct causes that
            # demand OPPOSITE outcomes (debug: failover-pair-healthy-active,
            # live c5.metal 2026-06-16):
            #
            #   (a) HEALTHY pair, manual failover (DEF-12-01): Octavia's
            #       user-triggered ``loadbalancer_failover`` API converges here
            #       with dead_idx=None on a fully-redundant LB. _identify_dead_idx
            #       returns None NOT because anything is dead, but because the
            #       native-BFD cistate ``instance`` field is index-blind (both
            #       nodes report ``llb-inst0``) so no single index can be named
            #       even though a MASTER is serving. There is NOTHING to rebuild
            #       — redundancy is already intact. This MUST be a no-op SUCCESS
            #       (push ACTIVE), not ERROR. Leaving it ERROR wedged
            #       octavia-tempest test_load_balancer_failover on every A/S LB.
            #
            #   (b) GENUINELY degraded / unreachable: no reachable node, no
            #       MASTER reported. Ambiguous — refuse to guess (CR-03 "skip
            #       rather than guess"); surface ERROR, touch no node.
            #
            # Distinguish via a reachable MASTER (index-independent health probe).
            if dead_idx is None:
                if self._pair_cluster_healthy(intent):
                    LOG.info(
                        "loxilb:amphora failover_pair lb=%s: both A/S nodes "
                        "healthy (a MASTER is serving); manual failover is a "
                        "no-op — redundancy already intact, nothing to rebuild. "
                        "Pushing ACTIVE without touching any node (T-09-19 "
                        "survivor protection preserved).",
                        lb_id,
                    )
                    status_pusher.push_lb_status(
                        lb_id,
                        provisioning_status=lib_consts.ACTIVE,
                        operating_status=lib_consts.ONLINE,
                    )
                    return
                LOG.error(
                    "loxilb:amphora failover_pair lb=%s could NOT positively "
                    "identify the dead A/S node AND no reachable node reports a "
                    "healthy MASTER (ambiguous cistate / cluster unreachable); "
                    "SKIPPING teardown+rebuild to avoid deleting the survivor "
                    "(T-09-19). No node is touched.",
                    lb_id,
                )
                status_pusher.push_lb_status(
                    lb_id, provisioning_status=lib_consts.ERROR
                )
                return
            LOG.info(
                "loxilb:amphora failover_pair lb=%s rebuilding dead node "
                "idx=%s (survivor untouched)",
                lb_id,
                dead_idx,
            )

            # Resolve the survivor's mgmt IP — the --cluster peer for the
            # rebuilt node (identical HA identity, Pitfall 6).
            try:
                survivor_ip = openstack_sdk_utils.get_loxilb_server_ip(
                    conn, lb_id
                )
            except Exception:
                survivor_ip = None

            # 3. Teardown ONLY the dead VM — PRESERVE the shared VIP
            # (deallocate_vip=False) and leave the survivor untouched. Both pair
            # VMs share the ``loxilb-{lb_id}`` name, so a name-based teardown
            # (teardown()/pair_teardown()) would delete BOTH — we must delete the
            # dead node by its specific server id. _teardown_dead_node owns that.
            try:
                self._teardown_dead_node(intent, dead_idx, conn)
            except Exception as td_exc:
                LOG.warning(
                    "loxilb:amphora failover_pair dead-node teardown failed "
                    "lb=%s idx=%s: %s (continuing — node may already be gone)",
                    lb_id,
                    dead_idx,
                    td_exc,
                )

            # 4. Boot a fresh VM at the SAME --self=dead_idx with the survivor
            # as the --cluster peer (identical HA identity). Same anti-affinity
            # group (re-resolved by name); nopreempt (D-06) -> rejoin as BACKUP.
            self._rebuild_node(intent, dead_idx, survivor_ip, conn)

            # 6. DB-replay onto the rebuilt node ONLY (idempotent).
            self._replay_tree_onto_node(intent, provider_lb)

            # 6b. Re-establish BFD peering across the survivor + rebuilt node
            # (U1/HA-AS-02). The rebuilt VM came up --self-only with a fresh IP,
            # so re-POST to BOTH nodes: the new node learns the survivor, and the
            # survivor re-peers to the new node's IP (its old session pointed at
            # the now-deleted dead IP). Idempotent + best-effort.
            self._establish_bfd_peering(conn, lb_id, intent)

            # 7. xSync-ready gate (BFDUp; bounded best-effort, D-02).
            try:
                new_ip = openstack_sdk_utils.get_loxilb_server_ip(conn, lb_id)
            except Exception:
                new_ip = None
            if new_ip:
                # bfd_timeout (passed by the auto-heal loop) bounds this wait so
                # a never-establishing BFD session does not block the single-
                # threaded HeartbeatService for the full vm_boot_timeout (debug
                # round2-autoheal-latency). None -> full vm_boot_timeout (the
                # manual Octavia loadbalancer_failover path, off the loop).
                self._wait_bfd_up(
                    new_ip, lb_id, timeout_override=bfd_timeout
                )

            # 7b. B3 (debug: as-vip-arp-master-only-pin): re-assert the
            # single-owner VIP pin after the rebuild. Election may have
            # moved the MASTER (the survivor promoted on the original
            # failure); this ADDs the VIP to the current MASTER and
            # REMOVEs it from the rebuilt BACKUP. Best-effort.
            self._pin_vip_on_master(conn, lb_id, intent)

            # 8. Single terminal ACTIVE/ONLINE push (D-15). nopreempt: VIP stays
            # on the survivor — we report the LB healthy, not which node is
            # MASTER.
            status_pusher.push_lb_status(
                lb_id,
                provisioning_status=lib_consts.ACTIVE,
                operating_status=lib_consts.ONLINE,
            )

        except Exception as outer_exc:
            LOG.error(
                "loxilb:amphora failover_pair unhandled exception lb=%s: %s",
                lb_id,
                outer_exc,
            )
            status_pusher.push_lb_status(
                lb_id, provisioning_status=lib_consts.ERROR
            )
            raise

    def _teardown_dead_node(self, intent: Any, dead_idx: int, conn: Any) -> None:
        """Delete ONLY the dead A/S VM, PRESERVING the survivor and the VIP.

        Both pair VMs share the ``loxilb-{lb_id}`` name, so a name-based delete
        would remove BOTH and cause a full outage — the very thing failover_pair
        exists to avoid. This deletes the dead node by its specific Nova server
        id (resolved per-index) and NEVER deallocates the shared VIP (the LB is
        not going away; only one node is being replaced).

        Best-effort and isolated: a failure here is logged and the rebuild still
        proceeds (the dead VM may already be gone). NEVER deallocates the VIP and
        NEVER touches the survivor.

        CR-03 (T-09-18) — IDENTITY, NOT POSITION: ``list_loxilb_servers_for_lb``
        returns plain Nova server objects in arbitrary list order, so a
        positional ``servers[dead_idx]`` pick could select the SURVIVING MASTER
        (BFD election is not index-deterministic, 09-SPIKE) and cause a full
        outage. Instead match the dead node by the BFD ``--self`` index stamped
        into Nova metadata at creation (LOXILB_SELF_IDX_META_KEY). If — and ONLY
        if — the dead node cannot be positively identified, SKIP the delete
        rather than guess: a lingering stale VM is recoverable; deleting the
        survivor is not.
        """
        try:
            servers = openstack_sdk_utils.list_loxilb_servers_for_lb(
                conn, intent.id
            )
        except Exception:
            servers = None

        servers = list(servers or [])
        survivor_idx = 1 - dead_idx

        # Map each server to its stamped --self index (None when untagged).
        # IMPORTANT: openstacksdk ``Server`` objects are UNHASHABLE
        # (``__hash__ = None``), so they MUST NOT be used as dict keys or set
        # members — doing so raised ``TypeError: unhashable type: 'Server'``
        # live (debug round2-autoheal-latency), crashing this teardown BEFORE
        # the dead VM was identified, so the stale dead VM was never reaped (and
        # then _establish_bfd_peering only ever resolved 1/2 nodes -> the
        # auto-heal BFD gate spun the full vm_boot_timeout). Use a plain list of
        # ``(server, idx)`` tuples — never a Server-keyed mapping.
        idx_by_server = [
            (srv, openstack_sdk_utils.get_server_self_idx(srv))
            for srv in servers
        ]

        dead_server = None
        # 1. Positive identity: a server whose metadata --self == dead_idx.
        for srv, sidx in idx_by_server:
            if sidx == dead_idx:
                dead_server = srv
                break

        # 2. Fallback that STILL never deletes the survivor: when exactly one of
        #    the two servers is positively tagged as the SURVIVOR, the OTHER
        #    (untagged / legacy) server is, by elimination, the dead node.
        if dead_server is None and len(servers) == 2:
            survivor_tagged = [
                srv for srv, sidx in idx_by_server
                if sidx == survivor_idx
            ]
            if len(survivor_tagged) == 1:
                survivor = survivor_tagged[0]
                others = [srv for srv in servers if srv is not survivor]
                if len(others) == 1:
                    dead_server = others[0]
                    LOG.info(
                        "loxilb:amphora failover_pair dead node identified by "
                        "elimination lb=%s dead_idx=%s (survivor idx=%s tagged; "
                        "dead VM untagged/legacy)",
                        intent.id,
                        dead_idx,
                        survivor_idx,
                    )

        if dead_server is None:
            # CR-03/T-09-18: refuse to guess. A positional pick could delete the
            # surviving MASTER -> full outage. Skip; the rebuild proceeds and a
            # later cycle (or operator) can reap any stale VM.
            LOG.warning(
                "loxilb:amphora failover_pair could NOT positively identify the "
                "dead server by --self metadata lb=%s dead_idx=%s "
                "(servers=%s, tagged=%s); SKIPPING teardown to avoid deleting "
                "the survivor (T-09-18). Rebuild proceeds.",
                intent.id,
                dead_idx,
                [getattr(s, "id", s) for s in servers],
                {getattr(s, "id", s): i for s, i in idx_by_server},
            )
            return

        dead_server_id = getattr(dead_server, "id", dead_server)
        # #47: delete driver-created Neutron ports (loxilb-base-* /
        # loxilb-member-port-*) attached to the dead node BEFORE deleting the
        # VM, while its interfaces are still enumerable. Nova does not
        # auto-delete these externally-created ports, so an A/S failover reap
        # leaks them and pins the tenant data subnet -> Neutron 409 on
        # delete_network/subnet (live-observed orphan loxilb-base-* ports).
        # Best-effort: never aborts the VM delete below.
        try:
            openstack_sdk_utils.delete_loxilb_ports_for_server(conn, dead_server_id)
        except Exception as e:
            LOG.warning(
                "loxilb: driver-port cleanup for server %s failed "
                "(best-effort, continuing to VM delete): %s",
                dead_server_id,
                e,
            )
        openstack_sdk_utils.delete_vm(conn, dead_server_id)
        LOG.info(
            "loxilb:amphora failover_pair deleted dead node lb=%s idx=%s "
            "server=%s (survivor + VIP preserved)",
            intent.id,
            dead_idx,
            dead_server_id,
        )

    def _rebuild_node(self, intent: Any, dead_idx: int, survivor_ip: str, conn: Any) -> None:
        """Boot a replacement VM at ``--self=dead_idx`` (identical HA identity).

        Re-resolves the same anti-affinity server group (by lb_id), builds the
        per-node HA user_data for ``dead_idx`` with the survivor's mgmt IP as the
        ``--cluster`` peer (Pitfall 6), then runs a one-node flow:
        LoxiLBComputeCreate (+ LoxiLBPlugVIPPort in l2_aap to re-attach the
        shared VIP AAP on the new base port). The shared VIP is NOT re-allocated
        (it was preserved by the deallocate_vip=False teardown).
        """
        # Same anti-affinity server group (re-resolve by lb_id; D-08).
        sg_id = None
        try:
            sg = openstack_sdk_utils.get_server_group_for_lb(conn, intent.id)
            sg_id = getattr(sg, "id", sg) if sg is not None else None
        except Exception:
            sg_id = None

        # Resolve image (same as the single/pair path, D-08).
        image_tag = getattr(self._config, "image_id", None) or None
        if not image_tag:
            tag = getattr(self._config, "image_tag", "loxilb")
            image = openstack_sdk_utils.find_image_by_tag(conn, tag)
            image_tag = image.id if image else tag

        flavor_name = getattr(self._config, "flavor_id", "")
        vip_mode = getattr(self._config, "vip_mode", "l2_aap")

        # Identical HA identity (Pitfall 6): SAME --self=dead_idx, survivor as
        # the --cluster peer.
        user_data = self._build_node_user_data(
            dead_idx, survivor_ip, survivor_ip, intent
        )

        flow = linear_flow.Flow("amphora-failover-rebuild-node")
        flow.add(
            LoxiLBComputeCreate(
                name="rebuild-compute-create",
                provides="loxilb_server_rebuild",
                inject={
                    "idx": dead_idx,
                    "user_data": user_data,
                    "scheduler_hints": {"group": sg_id},
                },
            )
        )
        if vip_mode == "l2_aap":
            # 5. Re-attach the shared VIP AAP on the new base port (dual-AAP,
            # one node). The VIP itself was preserved (deallocate_vip=False), but
            # LoxiLBPlugVIPPort still needs the vip_port OBJECT — retrieve the
            # existing Octavia VIP port via LoxiLBAllocateVIP (it RETRIEVES, does
            # not create). Without this, the rebuild flow has no producer for
            # loxilb_vip_port and taskflow raises MissingDependencies.
            flow.add(LoxiLBAllocateVIP(provides="loxilb_vip_port"))
            flow.add(
                LoxiLBPlugVIPPort(
                    name="rebuild-plug-vip",
                    rebind={"loxilb_server": "loxilb_server_rebuild"},
                )
            )

        store = {
            "lb_id": intent.id,
            "image_tag": image_tag,
            "flavor_name": flavor_name,
            "vip_subnet_id": intent.vip_subnet_id,
            "vip_port_id": getattr(intent, "vip_port_id", None),
            # IN-03: thread availability_zone so a rebuilt A/S node honours AZ
            # placement, for parity with pair_bootstrap (CR-02). The intent
            # carries the resolved AZ (LoadBalancer.availability_zone).
            "availability_zone": getattr(intent, "availability_zone", None),
        }

        from octavia.common import base_taskflow as _btf

        engine = _btf.BaseTaskFlowEngine().taskflow_load(flow, store=store)
        engine.run()
