"""Clean configuration handling for LoxiLB Octavia Driver."""

from typing import Any

from keystoneauth1 import loading as ks_loading
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.common import constants, ha_config

# WR-08: removed unused `from octavia.common import constants as octavia_constants`
# (imported but never referenced; also a TID251 quarantine import without a
# tracked replacement plan in config.py).

LOG = logging.getLogger(__name__)

# LoxiLB driver configuration group
loxilb_group = cfg.OptGroup(name="loxilb", title="LoxiLB Driver Configuration")

# Service Auth configuration group (do not register options, let keystoneauth1/oslo_config handle it)
service_auth_group = cfg.OptGroup(name="service_auth", title="OpenStack Service Authentication")

# Essential LoxiLB driver configuration options (only what's actually used)
loxilb_opts = [
    # API Configuration
    cfg.ListOpt(
        "api_endpoints",
        default=["http://localhost:8080"],
        help="List of LoxiLB API endpoints (comma-separated). "
        "Format: http://host:port or https://host:port",
    ),
    cfg.IntOpt(
        "api_timeout",
        default=constants.DEFAULT_API_TIMEOUT,
        min=1,
        max=300,
        help="Timeout for LoxiLB API calls in seconds",
    ),
    cfg.IntOpt(
        "api_retries",
        default=constants.DEFAULT_API_RETRIES,
        min=0,
        max=10,
        help="Number of retries for failed API calls",
    ),
    cfg.IntOpt(
        "api_retry_interval",
        default=constants.DEFAULT_API_RETRY_INTERVAL,
        min=1,
        max=60,
        help="Interval between API retry attempts in seconds",
    ),
    cfg.IntOpt(
        "api_connection_pool_size",
        default=10,
        min=1,
        max=100,
        help="Size of HTTP connection pool for LoxiLB API calls",
    ),
    cfg.IntOpt(
        "api_max_connections_per_pool",
        default=20,
        min=1,
        max=200,
        help="Maximum number of connections per pool",
    ),
    cfg.IntOpt(
        "api_port",
        default=None,
        min=1,
        max=65535,
        help="Default port for LoxiLB API (auto-detected if not set)",
    ),
    cfg.BoolOpt(
        "api_use_ssl",
        default=False,
        help="Use HTTPS for LoxiLB API communication",
    ),
    cfg.BoolOpt(
        "debug_api_calls",
        default=False,
        help="Enable debug logging for API calls",
    ),
    cfg.BoolOpt(
        "debug_resource_mapping",
        default=False,
        help="Enable debug logging for resource mapping",
    ),

    # LoxiLB Authentication (for LoxiLB API, not OpenStack)
    cfg.StrOpt(
        "loxilb_auth_type",
        default=constants.AUTH_TYPE_NONE,
        choices=[
            constants.AUTH_TYPE_NONE,
            constants.AUTH_TYPE_BASIC,
            constants.AUTH_TYPE_TOKEN,
            constants.AUTH_TYPE_TLS,
        ],
        help="Authentication type for LoxiLB API. Valid values: none, basic, token, tls.",
    ),
    cfg.StrOpt(
        "loxilb_username", 
        default="", 
        secret=True, 
        help="Username for LoxiLB basic authentication"
    ),
    cfg.StrOpt(
        "loxilb_password", 
        default="", 
        secret=True, 
        help="Password for LoxiLB basic authentication"
    ),
    cfg.StrOpt(
        "api_token",
        default="",
        secret=True,
        help="API token for LoxiLB token-based authentication",
    ),
    cfg.StrOpt(
        "tls_client_cert_file",
        default="",
        help="Path to TLS client certificate file for authentication",
    ),
    cfg.StrOpt(
        "tls_client_key_file",
        default="",
        help="Path to TLS client private key file for authentication",
    ),
    cfg.StrOpt(
        "tls_ca_cert_file",
        default="",
        help="Path to TLS CA certificate file for server verification",
    ),
    cfg.BoolOpt(
        "tls_verify_cert",
        default=True,
        help="Verify TLS server certificates",
    ),

    # Load Balancer Configuration
    cfg.StrOpt(
        "default_topology",
        default="SINGLE",
        choices=["SINGLE", "ACTIVE_STANDBY", "ACTIVE_ACTIVE"],
        help="Default topology for load balancer deployment",
    ),

    # Phase 3 ARCH-01 / D-55: BackendStrategy selection.
    # NOTE: distinct from default_topology above. default_topology is the LoxiLB-side
    # high-availability shape (SINGLE/ACTIVE_STANDBY/ACTIVE_ACTIVE of the LoxiLB cluster).
    # deployment_topology selects which BackendStrategy class instantiates at controller-worker
    # boot (external = operator-managed cluster; amphora_style = driver-managed VMs).
    cfg.StrOpt(
        "deployment_topology",
        default="external",
        choices=["external", "amphora_style"],
        help=(
            "BackendStrategy selection. 'external' = the driver programs an "
            "operator-managed LoxiLB cluster reachable at [loxilb] api_endpoints. "
            "'amphora_style' = the driver boots and manages a dedicated LoxiLB Nova "
            "VM per load balancer (requires image_id, flavor_id, network_id, "
            "security_group_ids and OpenStack credentials in [loxilb])."
        ),
    ),

    # Phase 4 VIP networking and amphora health/heartbeat opts (D-01/D-02/D-09/D-10)
    cfg.StrOpt(
        "vip_mode",
        default="l2_aap",
        choices=["bgp", "l2_aap"],
        help=(
            "VIP networking mode. 'bgp' = LoxiLB advertises the VIP via BGP (VIP-01). "
            "'l2_aap' = driver plumbs VIP via Neutron allowed-address-pairs (VIP-02). "
            "Can be overridden per-LB via Octavia flavor key 'vip_mode' (D-01)."
        ),
    ),
    # Phase 6 MATRIX-01 / D-07: per-LoxiLB-version adapter pin.
    # When None (default) the client auto-discovers the LoxiLB version on connect via
    # GET /version and routes to the matching adapter. When set, it PINS/overrides the
    # adapter selection (skips discovery). An unsupported value fails closed by raising
    # octavia-lib UnsupportedOptionError at client construction (never a silent default).
    cfg.StrOpt(
        "api_version",
        default=None,
        help=(
            "Pin the LoxiLB API version adapter (e.g. 'v6.0'). When unset, the driver "
            "auto-discovers the LoxiLB version on connect via GET /version. An "
            "unsupported value raises UnsupportedOptionError (fails closed)."
        ),
    ),
    cfg.IntOpt(
        "vm_boot_timeout",
        default=600,
        min=60,
        max=1800,
        help="Seconds to wait for LoxiLB VM to pass health check before reporting ERROR (AMPH-03/D-09).",
    ),
    cfg.IntOpt(
        "health_poll_interval",
        default=5,
        min=1,
        max=30,
        help="Seconds between LoxiLB health-poll attempts during bootstrap (AMPH-03/D-09).",
    ),
    cfg.IntOpt(
        "heartbeat_interval",
        default=30,
        min=5,
        max=59,
        help=(
            "Seconds between heartbeat operating_status pushes via DriverLibrary (RUNTIME-09). "
            "Must be < 60 so octavia-health-manager does not flip LBs to ERROR."
        ),
    ),

    # Phase 9 driver-managed ACTIVE_STANDBY HA opts (HA-AS-02).
    # Consumed by common/ha_config.py per-node cloud-init builders and the
    # 09-04 pair_bootstrap / 09-05 auto-heal paths.
    cfg.StrOpt(
        "ha_mode",
        default=constants.DEFAULT_HA_MODE,
        choices=constants.HA_MODES,
        help=(
            "In-guest HA mechanism for a driver-managed ACTIVE_STANDBY LoxiLB "
            "VM pair (D-03). 'bfd' (default, D-04) = native in-process BFD "
            "self-election with xSync via --cluster (readiness gate = "
            "/config/bfd/all BFDUp). 'keepalived' (D-05) = VRRP + the loxilb "
            "--cluster drop-in for conntrack sync."
        ),
    ),
    cfg.StrOpt(
        "anti_affinity_policy",
        default="soft-anti-affinity",
        choices=["anti-affinity", "soft-anti-affinity"],
        help=(
            "Nova server-group policy for the driver-managed ACTIVE_STANDBY VM "
            "pair (D-08). 'soft-anti-affinity' (default) places the two nodes on "
            "distinct compute hosts WHEN capacity allows and falls back to "
            "co-location otherwise — required for single-compute-host clouds "
            "(e.g. an all-in-one DevStack/testbed), where hard 'anti-affinity' is "
            "unsatisfiable and Nova returns NoValidHost for the second VM. Set "
            "'anti-affinity' on multi-host clouds to hard-guarantee host "
            "separation for the HA pair."
        ),
    ),
    cfg.IntOpt(
        "bfd_interval",
        default=ha_config.DEFAULT_BFD_INTERVAL,
        min=constants.MIN_BFD_INTERVAL,
        max=constants.MAX_BFD_INTERVAL,
        help=(
            "BFD transmit interval in microseconds for native-BFD HA. Default "
            "100000 (100 ms) is LoxiLB's own --ka default, live-observed in "
            "09-SPIKE.md; down-detection ~ bfd_retry x bfd_interval."
        ),
    ),
    cfg.IntOpt(
        "bfd_retry",
        default=ha_config.DEFAULT_BFD_RETRY,
        min=constants.MIN_BFD_RETRY,
        max=constants.MAX_BFD_RETRY,
        help=(
            "BFD down-detect multiplier (consecutive missed packets) for "
            "native-BFD HA. Default 3 (09-SPIKE.md); down-timer ~ retry x "
            "interval ~ 300 ms (req #6 debounced)."
        ),
    ),
    cfg.StrOpt(
        "bfd_peer_network",
        default="mgmt",
        choices=["mgmt", "vip"],
        help=(
            "Which network the driver-managed A/S pair runs its post-boot BFD "
            "peering session over (HA-AS-02 / U1). 'mgmt' (default) peers over "
            "the LoxiLB management network (lb-mgmt-net) — the same net the "
            "worker reaches the API on, so both nodes are always mutually "
            "reachable and a whole-VM failure is detected cleanly; VIP ownership "
            "still follows the cluster election on the VIP net regardless of "
            "this choice. 'vip' peers over the VIP/tenant data network instead "
            "(each node's fixed IP on vip_subnet), useful when management-plane "
            "liveness must not mask a data-path partition. Falls back to the "
            "mgmt IP when the selected-net IP cannot be resolved."
        ),
    ),
    cfg.BoolOpt(
        "preempt",
        default=False,
        help=(
            "When False (default, D-06 nopreempt) a recovered ex-master rejoins "
            "as BACKUP and the survivor keeps the VIP, avoiding a second "
            "data-path blip. Set True to restore strict-priority preemption."
        ),
    ),
    cfg.IntOpt(
        "preempt_delay",
        default=0,
        min=0,
        max=3600,
        help=(
            "Seconds a higher-priority node waits before preempting (only "
            "meaningful when preempt=True). 0 = immediate."
        ),
    ),
    cfg.BoolOpt(
        "auto_heal_enabled",
        default=True,
        help=(
            "Config-gated default-on auto-heal (D-07): when True, the driver "
            "re-provisions a failed LoxiLB A/S node to restore the pair. Set "
            "False to leave a degraded pair for manual operator intervention."
        ),
    ),
    cfg.IntOpt(
        "auto_heal_bfd_timeout",
        default=120,
        min=10,
        max=600,
        help=(
            "Seconds the auto-heal rebuild waits for the rebuilt A/S node's BFD "
            "session to reach BFDUp before degrading to best-effort (D-02). "
            "Deliberately MUCH lower than vm_boot_timeout (default 600): the "
            "auto-heal failover_pair runs SYNCHRONOUSLY on the single-threaded "
            "HeartbeatService loop, so a full-vm_boot_timeout BFD wait blocks "
            "EVERY subsequent heartbeat cycle and starves detection of a second "
            "consecutive dead node (debug round2-autoheal-latency: a 600s BFD "
            "spin delayed round-2 detection ~10 min, blowing the gate RECOVER "
            "ceiling). The wait already degrades best-effort on timeout; this "
            "just bounds how long it may stall the detection loop."
        ),
    ),
    cfg.IntOpt(
        "bfd_master_reboot_attempts",
        default=2,
        min=0,
        max=3,
        help=(
            "After a driver-managed A/S pair boots, the create flow verifies a "
            "single BFD MASTER was elected before pinning the VIP. Some OSS "
            "LoxiLB VM images intermittently DROP a node's initial BFD POST on "
            "FIRST boot, leaving BOTH nodes NOT_DEFINED (no MASTER) — so "
            "_pin_vip_on_master correctly refuses to pin (skip-rather-than-guess) "
            "and the VIP black-holes (as-bfd-onenode-drops-initial-post). A bare "
            "BFD re-POST does NOT recover it; a node REBOOT (fresh boot) does. "
            "This bounds how many times the create flow HARD-reboots the pair + "
            "re-POSTs BFD to elect a MASTER before degrading best-effort (the "
            "heartbeat role hook still reconciles the pin once a MASTER appears). "
            "0 disables the recovery (prior behavior)."
        ),
    ),
    cfg.StrOpt(
        "auth_pass",
        default=None,
        secret=True,
        help=(
            "Shared VRRP authentication password for the keepalived HA path "
            "(D-05). Required and consumed ONLY when ha_mode=keepalived; "
            "registered secret=True so oslo redacts it from config dumps/logs "
            "(T-09-05). Never a hard-coded sample literal (T-09-01)."
        ),
    ),

    # Worker Configuration
    cfg.IntOpt(
        "worker_threads",
        default=4,
        min=1,
        max=32,
        help="Number of worker threads for processing requests",
    ),

    # RPC Configuration
    cfg.StrOpt(
        "rpc_topic",
        default="loxilb_octavia",
        help="RPC topic for LoxiLB driver communication",
    ),

    # Health Check Configuration
    cfg.IntOpt(
        "default_health_check_interval",
        default=30,
        min=1,
        max=3600,
        help="Default health check interval in seconds",
    ),
    cfg.IntOpt(
        "default_health_check_timeout",
        default=10,
        min=1,
        max=300,
        help="Default health check timeout in seconds",
    ),
    cfg.IntOpt(
        "default_health_check_retries",
        default=3,
        min=1,
        max=10,
        help="Default health check max retries",
    ),
    cfg.IntOpt(
        "default_health_check_rise_threshold",
        default=3,
        min=1,
        max=10,
        help="Default health check rise threshold",
    ),
    cfg.IntOpt(
        "default_health_check_fall_threshold",
        default=3,
        min=1,
        max=10,
        help="Default health check fall threshold",
    ),

    # NAT Configuration
    cfg.StrOpt(
        "nat_mode",
        default="SNAT",
        choices=["SNAT", "DNAT", "FULLNAT", "ONEARM"],
        help="NAT mode for load balancer",
    ),

    # Network Configuration
    cfg.StrOpt(
        "mgmt_network_id",
        default="",
        help="ID of the Octavia management network for LoxiLB VMs",
    ),
    cfg.BoolOpt(
        "use_mgmt_network",
        default=True,
        help="Whether to attach LoxiLB VMs to the management network",
    ),
    cfg.StrOpt(
        "mgmt_subnet_id",
        default="",
        help="ID of the management subnet to use for LoxiLB VMs",
    ),

    # VM Configuration (Essential for VM creation)
    cfg.StrOpt(
        "image_id",
        default="",
        help="LoxiLB VM image ID (required)",
    ),
    cfg.StrOpt(
        "flavor_id",
        default="",
        help="OpenStack flavor for LoxiLB VMs (required)",
    ),
    cfg.ListOpt(
        "security_group_ids",
        default=[],
        help="Security group IDs for LoxiLB VMs (required)",
    ),
    cfg.StrOpt(
        "network_id",
        default="",
        help="Management network ID for LoxiLB VMs (required)",
    ),
    cfg.StrOpt(
        "key_name",
        default="",
        help="SSH key name for LoxiLB VM instances (leave empty to create VMs without SSH key)",
    ),

    # OpenStack Authentication (moved from service_auth for backward compatibility)
    # NOTE: These should eventually be moved to [service_auth] group
    cfg.StrOpt(
        "auth_url",
        default="http://localhost:5000",
        help="OpenStack Keystone authentication URL",
    ),
    cfg.StrOpt(
        "auth_type",
        default="password",
        help="OpenStack authentication type",
    ),
    cfg.StrOpt(
        "username",
        default="octavia",
        help="OpenStack authentication username",
    ),
    cfg.StrOpt(
        "password",
        default="",
        secret=True,
        help="OpenStack authentication password",
    ),
    cfg.StrOpt(
        "project_name",
        default="service",
        help="OpenStack project name",
    ),
    cfg.StrOpt(
        "user_domain_name",
        default="Default",
        help="OpenStack user domain name",
    ),
    cfg.StrOpt(
        "project_domain_name",
        default="Default",
        help="OpenStack project domain name",
    ),

    # ID Mapping Storage (legacy JSON file path + migration flag)
    cfg.StrOpt(
        "id_mapping_storage_path",
        default="/var/lib/octavia/loxilb_id_mappings.json",
        help=(
            "DEPRECATED — kept through v1 only as the source path for the one-time "
            "JSON-to-DB migration triggered by [loxilb] migrate_legacy_mappings=true. "
            "After successful migration the file is renamed and this option becomes "
            "a no-op. Slated for removal in v1.x."
        ),
    ),
    cfg.BoolOpt(
        "migrate_legacy_mappings",
        default=False,
        help=(
            "Opt-in flag to run a one-shot JSON-to-DB migration of "
            "id_mapping_storage_path on next controller-worker startup. After a "
            "successful run the source file is renamed and subsequent restarts "
            "no-op even if this stays True. On corrupt JSON the worker fails to "
            "start; operator must inspect the quarantined .corrupt-*.bak file."
        ),
    ),
]

def register_opts(conf):
    """Register configuration options."""
    conf.register_group(loxilb_group)
    conf.register_opts(loxilb_opts, group=loxilb_group)
    
    # Register service_auth group for keystoneauth1
    conf.register_group(service_auth_group)
    ks_loading.register_auth_conf_options(conf, service_auth_group.name)
    ks_loading.register_session_conf_options(conf, service_auth_group.name)

def validate_config(conf: Any) -> None:
    """Validate configuration options.

    Raises cfg.RequiredOptError or cfg.ConfigFileValueError on invalid config.
    Returns None on success (callers must NOT treat the return value as an
    error list — CR-07 / WR-04).
    """
    if not conf.loxilb.api_endpoints:
        raise cfg.RequiredOptError("api_endpoints")
    
    # Validate required VM options
    required_vm_opts = ['image_id', 'flavor_id', 'network_id']
    for opt in required_vm_opts:
        if not getattr(conf.loxilb, opt):
            LOG.warning(f"Required option 'loxilb.{opt}' is not set. VM creation may fail.")
    
    if not conf.loxilb.security_group_ids:
        LOG.warning("security_group_ids is not set. VM creation may fail.")
    
    # Validate API endpoints format
    for endpoint in conf.loxilb.api_endpoints:
        if not (endpoint.startswith('http://') or endpoint.startswith('https://')):
            raise cfg.ConfigFileValueError(
                f"Invalid API endpoint format: {endpoint}. "
                "Must start with http:// or https://"
            )

def setup_logging(conf):
    """Setup logging configuration for the driver."""
    logging.setup(conf, "octavia_loxilb_driver")

def list_opts():
    """Return a list of oslo_config options available in the library."""
    return [(loxilb_group, loxilb_opts)]
