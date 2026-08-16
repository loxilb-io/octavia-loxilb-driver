"""Constants for LoxiLB Octavia Driver."""

from octavia_lib.common import constants as lib_consts

# Driver identification
PROVIDER_NAME = "loxilb"
PROVIDER_DESCRIPTION = "LoxiLB Load Balancer Provider"

# RPC namespace for LoxiLB controller worker (D-53 / RUNTIME-03).
# This replaces the private octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT
# usage so the driver no longer borrows Octavia's internal controller namespace.
LOXILB_RPC_NAMESPACE = "loxilb_provider"

# LoxiLB API endpoints
DEFAULT_API_PORT = 11111
DEFAULT_API_TIMEOUT = 30
DEFAULT_API_RETRIES = 3
DEFAULT_API_RETRY_INTERVAL = 5

# LoxiLB version discovery (MATRIX-01 / D-06, D-07).
# The real swagger endpoint is GET /version -> VersionGetEntry {version, buildInfo}
# (vendored public spec 3rdparty/loxilb/api/swagger.yml, definitions key
# VersionGetEntry; security: [] = no auth).
# NOTE: this is the genuine version path; the wrong "/config/version" must never appear.
LOXILB_VERSION_PATH = "/netlox/v1/version"

# --- Internal adapter version keys (stable identifiers, decoupled from build strings) ---
LOXILB_VERSION_KEY_OSS = "oss"
LOXILB_VERSION_KEY_PRIMARY = "v6.0"
LOXILB_VERSION_KEY_SECOND = "v5.9"

# The literal string a PUBLIC loxilb-io/loxilb build reports at GET /netlox/v1/version.
# NOTE THE MISSING "v": upstream's Makefile strips it deliberately
# (`override VERSION:=$(patsubst v%,%,$(VERSION))`), so the v0.9.8.8 release binary
# reports "0.9.8.8". Confirmed by `strings` on loxilb_0.9.8.8-amd64.deb and by this
# repo's own live record at docs/LOXILB-VM-IMAGES.md ("Verified boot" section).
# The GIT TAG (which does carry the "v") lives in .loxilb-version and is the CODEGEN
# input pin — a different record with a different shape. Do not conflate them.
LOXILB_OSS_VERSION = "0.9.8.8"

# Fallback used by LoxiLBAPIClient._select_adapter_by_endpoint_probe() when /version is
# unavailable (genuinely old builds). It MUST remain a key of SUPPORTED_LOXILB_VERSIONS:
# that call site uses a bare [] subscript, so a non-key raises a raw KeyError instead of
# the designed fail-closed UnsupportedOptionError. Enforced by
# test_primary_version_is_an_allowlist_key.
# It points at the OSS string on purpose: an unknown old build is gated by the NARROW
# public surface (sel 0-6 / mode 0-5), never the wider enterprise one. Conservative
# direction only.
LOXILB_PRIMARY_VERSION = LOXILB_OSS_VERSION
LOXILB_SECOND_VERSION = "v5.9"

# Allowlist mapping a discovered/recorded LoxiLB version string -> internal version key.
# Discovery maps ONLY against this allowlist (T-06-01): any version string not present
# here is unsupported and raises octavia-lib UnsupportedOptionError. The raw /version
# response is untrusted input and must never select code paths beyond this set.
SUPPORTED_LOXILB_VERSIONS = {
    # --- PUBLIC OSS builds: real strings emitted by GET /netlox/v1/version ---
    "0.9.8.8": LOXILB_VERSION_KEY_OSS,  # v0.9.8.8 release qcow2 / .deb / ghcr image
    "0.9.8.6-beta": LOXILB_VERSION_KEY_OSS,  # ghcr :v0.9.8.6 AND :v0.9.8.7 (stale const)
    "0.9.8-dev": LOXILB_VERSION_KEY_OSS,  # ghcr :latest / :latest-amd64 / source builds
    # --- PIN-ONLY SENTINELS: not discovery keys ---
    # No build has ever reported "v6.0" or "v5.9". They are placeholders that exist so an
    # operator can pin `[loxilb] api_version = v6.0` against the internal enterprise build,
    # which cicd/octavia-aws-testbed/deploy-loxilb-{amphora,external,appliance}.sh do in
    # three places. Auto-discovery will never resolve to them.
    "v6.0": LOXILB_VERSION_KEY_PRIMARY,
    "v5.9": LOXILB_VERSION_KEY_SECOND,
}

# LoxiLB API paths
API_PATHS = {
    # Status endpoints
    "status": "/netlox/v1/version",
    # Load balancer endpoints
    "loadbalancer": "/netlox/v1/config/loadbalancer",
    "loadbalancer_all": "/netlox/v1/config/loadbalancer/all",
    "loadbalancer_by_name": "/netlox/v1/config/loadbalancer/name",
    "loadbalancer_by_service": "/netlox/v1/config/loadbalancer/externalipaddress",
    # Endpoint endpoints (for health monitoring)
    "endpoint": "/netlox/v1/config/endpoint",
    "endpoint_all": "/netlox/v1/config/endpoint/all",
    "endpoint_by_ip": "/netlox/v1/config/endpoint/epipaddress",  # Add /{ip_address} for specific endpoint
    "endpoint_host_state": "/netlox/v1/config/endpointhoststate",
    # Cluster-instance state (HA role: MASTER/BACKUP/FAULT/NOT_DEFINED) —
    # 3rdparty/loxilb/api/swagger.yml, path '/config/cistate/all' -> definitions
    # key CIStatusGetEntry. NODE-LOCAL: each node answers only for itself, so the
    # cistate poller (octavia_loxilb_driver/ha/) polls EVERY node, never
    # round-robin (FR-HA-01).
    "cistate_all": "/netlox/v1/config/cistate/all",
    # Native-BFD session state (HA-AS-02 xSync readiness gate). 09-SPIKE: the
    # driver gates "redundancy restored" on GET /config/bfd/all state==BFDUp,
    # NOT cistate .sync (which is null when idle). swagger: GetConfigBfdAll.
    "bfd_all": "/netlox/v1/config/bfd/all",
    # Native-BFD session create/delete (HA-AS-02 / U1 post-boot peering). The
    # A/S pair boots --self-only (peer IPs unknown pre-boot); the worker POSTs a
    # BfdEntry to EACH node once both VMs are up so the in-guest cluster module
    # starts the BFD session and elects a MASTER. swagger: PostConfigBfd /
    # DeleteConfigBfdRemoteIPRemoteIP. {remote_ip} is appended for the delete.
    "bfd": "/netlox/v1/config/bfd",
    "bfd_remote": "/netlox/v1/config/bfd/remoteIP",
    # Metrics endpoints (from swagger.yml)
    "metrics_config": "/netlox/v1/config/metrics",
    # Verified against the vendored public spec (3rdparty/loxilb/api/swagger.yml,
    # pinned by .loxilb-version): all five paths below are present, as
    # basePath '/netlox/v1' + '/metrics', '/metrics/lbrulecount',
    # '/metrics/lbprocessedtraffic', '/metrics/epdisttraffic' and
    # '/metrics/servicedisttraffic'. None is absent at this pin. (Phase 14.6
    # SWAP-08 resolved the Plan 01-01 TODO that waited on a populated vendor
    # tree; the spec is now tracked in-repo, so this is re-checkable by grep.)
    "metrics": "/netlox/v1/metrics",
    "metrics_lbrulecount": "/netlox/v1/metrics/lbrulecount",
    "metrics_lbprocessedtraffic": "/netlox/v1/metrics/lbprocessedtraffic",
    "metrics_epdisttraffic": "/netlox/v1/metrics/epdisttraffic",
    "metrics_servicedisttraffic": "/netlox/v1/metrics/servicedisttraffic",
    # Connection tracking endpoints
    "conntrack": "/netlox/v1/config/conntrack",
    "conntrack_all": "/netlox/v1/config/conntrack/all",
}

# Authentication types
AUTH_TYPE_NONE = "none"
AUTH_TYPE_BASIC = "password"
AUTH_TYPE_TOKEN = "token"  # nosec B105  auth-type enum value, not a credential (false positive)
AUTH_TYPE_TLS = "tls"

# LoxiLB Load Balancing Algorithm values from swagger.yml
LB_ALGORITHM_ROUND_ROBIN = 0  # Round Robin
LB_ALGORITHM_HASH = 1  # Hash-based 
LB_ALGORITHM_PRIORITY = 2  # Priority-based
LB_ALGORITHM_PERSISTENCE = 3  # Session persistence (source IP)
LB_ALGORITHM_LEAST_CONNECTIONS = 4  # Least connections

# Load balancer algorithms (mapping Octavia to LoxiLB)
LB_ALGORITHM_MAP = {
    lib_consts.LB_ALGORITHM_ROUND_ROBIN: LB_ALGORITHM_ROUND_ROBIN,
    lib_consts.LB_ALGORITHM_LEAST_CONNECTIONS: LB_ALGORITHM_LEAST_CONNECTIONS,
    lib_consts.LB_ALGORITHM_SOURCE_IP: LB_ALGORITHM_PERSISTENCE,
    lib_consts.LB_ALGORITHM_SOURCE_IP_PORT: LB_ALGORITHM_HASH,
    # Default to round robin if not specified
    None: LB_ALGORITHM_ROUND_ROBIN,
}

# Session persistence types
SESSION_PERSISTENCE_MAP = {
    lib_consts.SESSION_PERSISTENCE_SOURCE_IP: "source_ip",
    lib_consts.SESSION_PERSISTENCE_HTTP_COOKIE: "http_cookie",
    lib_consts.SESSION_PERSISTENCE_APP_COOKIE: "app_cookie",
}

# Protocol mapping
PROTOCOL_MAP = {
    lib_consts.PROTOCOL_TCP: "tcp",
    lib_consts.PROTOCOL_UDP: "udp",
    lib_consts.PROTOCOL_SCTP: "sctp",
    lib_consts.PROTOCOL_HTTP: "tcp",  # HTTP over TCP  
    lib_consts.PROTOCOL_HTTPS: "tcp",  # HTTPS over TCP
    lib_consts.PROTOCOL_TERMINATED_HTTPS: "tcp",  # Terminated HTTPS over TCP
    lib_consts.PROTOCOL_PROXY: "tcp",  # Proxy protocol over TCP
    lib_consts.PROTOCOL_PROXYV2: "tcp",  # Proxy v2 protocol over TCP
}

# Health monitor types
# NOTE (#35): keyed by BOTH octavia-lib's canonical hyphenated UDP-CONNECT
# (lib_consts.HEALTH_MONITOR_UDP_CONNECT) AND this driver's internal underscore
# canonical "UDP_CONNECT". The #28 intent adapter normalizes inbound UDP-CONNECT
# -> UDP_CONNECT so the pydantic literal validates; the update/merge path then
# carries the underscore form into these maps. The create path still passes the
# raw octavia hyphen form. Both spellings must resolve or the update path 500s
# ("Unsupported health monitor type: UDP_CONNECT") and probe-build silently
# falls back to a TCP probe for a UDP monitor.
HEALTH_MONITOR_TYPE_MAP = {
    lib_consts.HEALTH_MONITOR_HTTP: "http",
    lib_consts.HEALTH_MONITOR_HTTPS: "https",
    lib_consts.HEALTH_MONITOR_TCP: "tcp",
    lib_consts.HEALTH_MONITOR_SCTP: "sctp",
    lib_consts.HEALTH_MONITOR_UDP_CONNECT: "udp",
    "UDP_CONNECT": "udp",  # #35: driver-internal underscore canonical
    lib_consts.HEALTH_MONITOR_PING: "ping",
}

# Operating status mapping (Octavia to LoxiLB)
OPERATING_STATUS_MAP = {
    "ONLINE": lib_consts.ONLINE,
    "OFFLINE": lib_consts.OFFLINE,
    "DEGRADED": lib_consts.DEGRADED,
    "ERROR": lib_consts.ERROR,
    "NO_MONITOR": lib_consts.NO_MONITOR,
}

# NOTE (2026-07-06): the legacy ENDPOINT_STATE_MAP {green,yellow,red} and its reverse
# MEMBER_STATUS_TO_ENDPOINT_STATE were REMOVED as dead code. Their vocabulary never
# matched LoxiLB's real currState {ok,nok,red} (rules.go) and nothing wired them into
# the live path. Endpoint-state -> member operating_status is owned solely by
# heartbeat_service.map_endpoint_state_to_member_status(). Do NOT re-add a
# constants-level state map.

# LoxiLB endpoint probe types
# NOTE (#35): see HEALTH_MONITOR_TYPE_MAP above — both the octavia hyphenated
# UDP-CONNECT and the driver-internal underscore UDP_CONNECT must resolve.
# _validate_healthmonitor (membership test) and _build_endpoint_config
# (.get(hm_type, "tcp")) both consume this map; a missing underscore alias
# rejects the update path and degrades a UDP probe to TCP.
ENDPOINT_PROBE_TYPE_MAP = {
    lib_consts.HEALTH_MONITOR_HTTP: "http",
    lib_consts.HEALTH_MONITOR_HTTPS: "https",
    lib_consts.HEALTH_MONITOR_TCP: "tcp",
    lib_consts.HEALTH_MONITOR_UDP_CONNECT: "udp",
    "UDP_CONNECT": "udp",  # #35: driver-internal underscore canonical
    lib_consts.HEALTH_MONITOR_PING: "ping",
}

# Provisioning status mapping
PROVISIONING_STATUS_MAP = {
    "ACTIVE": lib_consts.ACTIVE,
    "PENDING_CREATE": lib_consts.PENDING_CREATE,
    "PENDING_UPDATE": lib_consts.PENDING_UPDATE,
    "PENDING_DELETE": lib_consts.PENDING_DELETE,
    "DELETED": lib_consts.DELETED,
    "ERROR": lib_consts.ERROR,
}

# Resource types
RESOURCE_TYPE_LOADBALANCER = "loadbalancer"
RESOURCE_TYPE_LISTENER = "listener"
RESOURCE_TYPE_POOL = "pool"
RESOURCE_TYPE_MEMBER = "member"
RESOURCE_TYPE_HEALTHMONITOR = "healthmonitor"
RESOURCE_TYPE_L7POLICY = "l7policy"
RESOURCE_TYPE_L7RULE = "l7rule"

# LoxiLB Load Balancer Modes from swagger.yml
LB_MODE_DNAT = 0  # Destination NAT
LB_MODE_ONE_ARM = 1  # One-arm load balancing
LB_MODE_FULL_NAT = 2  # Full NAT
LB_MODE_DSR = 3  # Direct Server Return
LB_MODE_FULL_PROXY = 4  # Full Proxy
LB_MODE_HOST_ONE_ARM = 5  # Host One-arm

# LoxiLB Security Modes from swagger.yml
LB_SECURITY_PLAIN = 0  # Plain (no security)
LB_SECURITY_HTTPS = 1  # HTTPS/TLS
LB_SECURITY_E2E_HTTPS = 2  # End-to-end HTTPS

# LoxiLB specific constants
LOXILB_RESOURCE_PREFIX = "octavia-"
LOXILB_NAMESPACE_PREFIX = "lb-ns-"
# Canonical version source is octavia_loxilb_driver/version.py (per Phase 1 QUALITY-10).
# Phase 7 REL-01 will migrate to setuptools_scm. Do NOT hardcode version here.
from octavia_loxilb_driver.version import (  # noqa: E402,F401,I001
    DRIVER_NAME,
    __version__ as DRIVER_VERSION,
)

# Default configuration values
DEFAULT_CONFIG = {
    "api_timeout": DEFAULT_API_TIMEOUT,
    "api_retries": DEFAULT_API_RETRIES,
    "api_retry_interval": DEFAULT_API_RETRY_INTERVAL,
    "auth_type": AUTH_TYPE_NONE,
    "default_algorithm": lib_consts.LB_ALGORITHM_ROUND_ROBIN,
    "enable_health_monitor": True,
    "default_health_check_interval": 5,
    "default_health_check_timeout": 3,
    "default_health_check_retries": 3,
    "worker_threads": 4,
    "enable_resource_caching": True,
    "cache_timeout": 300,
    "log_level": "INFO",
    "metrics_enabled": False,
    "enable_failover": True,
    "cluster_health_check_interval": 60,
}


# Error codes
class ErrorCodes:
    """LoxiLB specific error codes."""

    API_CONNECTION_ERROR = "LOXILB_API_CONNECTION_ERROR"
    API_TIMEOUT_ERROR = "LOXILB_API_TIMEOUT_ERROR"
    API_AUTH_ERROR = "LOXILB_API_AUTH_ERROR"
    RESOURCE_NOT_FOUND = "LOXILB_RESOURCE_NOT_FOUND"
    RESOURCE_CONFLICT = "LOXILB_RESOURCE_CONFLICT"
    INVALID_CONFIGURATION = "LOXILB_INVALID_CONFIGURATION"
    CLUSTER_UNAVAILABLE = "LOXILB_CLUSTER_UNAVAILABLE"


# HTTP status codes for LoxiLB API
HTTP_OK = 200
HTTP_CREATED = 201
HTTP_ACCEPTED = 202
HTTP_NO_CONTENT = 204
HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409
HTTP_INTERNAL_SERVER_ERROR = 500
HTTP_SERVICE_UNAVAILABLE = 503

# Retry configuration
RETRY_ATTEMPTS = 3
RETRY_BACKOFF_FACTOR = 2
RETRY_EXCEPTIONS = (
    "requests.exceptions.ConnectionError",
    "requests.exceptions.Timeout",
    "requests.exceptions.HTTPError",
)

# Logging format
LOG_FORMAT = "%(asctime)s %(name)s %(levelname)s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Resource naming
MAX_RESOURCE_NAME_LENGTH = 255
RESOURCE_NAME_PATTERN = r"^[a-zA-Z0-9][a-zA-Z0-9_-]*[a-zA-Z0-9]$"

# Network configuration
DEFAULT_VIP_NETWORK = "provider"
DEFAULT_MGMT_NETWORK = "octavia-mgmt"

# SSL/TLS configuration
DEFAULT_TLS_VERSIONS = ["TLSv1.2", "TLSv1.3"]
DEFAULT_SSL_CIPHERS = "HIGH:!aNULL:!MD5:!3DES:!RC4"

# Performance limits
MAX_CONNECTIONS_PER_LB = 100000
MAX_LISTENERS_PER_LB = 10
MAX_POOLS_PER_LB = 10
MAX_MEMBERS_PER_POOL = 1000
MAX_HEALTH_MONITORS_PER_POOL = 5

# Cluster configuration
CLUSTER_MODE_ACTIVE_STANDBY = "active_standby"
CLUSTER_MODE_ACTIVE_ACTIVE = "active_active"
DEFAULT_CLUSTER_MODE = CLUSTER_MODE_ACTIVE_STANDBY

# Phase 9 driver-managed ACTIVE_STANDBY HA (HA-AS-02).
# ha_mode selects the in-guest HA mechanism written into per-node cloud-init by
# common/ha_config.py (D-03). 'bfd' (default, D-04) uses native in-process BFD
# self-election (09-SPIKE: readiness gate = /config/bfd/all BFDUp, NOT cistate
# .sync); 'keepalived' (D-05) uses VRRP + the loxilb --cluster drop-in for xSync.
HA_MODE_BFD = "bfd"
HA_MODE_KEEPALIVED = "keepalived"
HA_MODES = [HA_MODE_BFD, HA_MODE_KEEPALIVED]
DEFAULT_HA_MODE = HA_MODE_BFD

# BFD interval/retry config-opt defaults are sourced from common/ha_config.py
# (DEFAULT_BFD_INTERVAL = 100000 us = 100 ms, DEFAULT_BFD_RETRY = 3 — LoxiLB's
# own --ka defaults, live-observed in 09-SPIKE.md). The oslo IntOpt bounds below
# bracket sane operational values (interval in microseconds; retry multiplier).
MIN_BFD_INTERVAL = 50000      # 50 ms floor (sub-50ms risks BFD flap)
MAX_BFD_INTERVAL = 5000000    # 5 s ceiling
MIN_BFD_RETRY = 2             # < 2 makes a single dropped packet a failover
MAX_BFD_RETRY = 20

# Default LoxiLB cluster-instance name (loxilb common.go:48 CIDefault =
# "llb-inst0"). CIInit always seeds ClusterMap[CIDefault] regardless of
# --self/--cluster, so a --self-only boot still owns this instance and can
# receive a post-boot BFD session POSTed against it (HA-AS-02 / U1).
LOXILB_CI_DEFAULT_INSTANCE = "llb-inst0"

# loxilb's CIBFDSessionAdd hard-rejects an interval below BFDMinSysTXIntervalUs
# (pkg/proto/bfd.go:50 = 100000 us). The post-boot BFD POST must never send a
# value under this floor or loxilb returns 400 "bfd interval too low".
LOXILB_BFD_MIN_TX_INTERVAL_US = 100000

# Anti-affinity Nova server group name prefix for an A/S LoxiLB VM pair (D-08).
LOXILB_AS_SERVER_GROUP_PREFIX = "loxilb-as-"

# Metrics and monitoring
METRICS_UPDATE_INTERVAL = 30
HEALTH_CHECK_INTERVAL = 60
RESOURCE_CLEANUP_INTERVAL = 3600

# Additional operating status constants not in octavia_lib
DISABLED = "DISABLED"

# Status constants for compatibility when octavia_lib is not available
PROVISIONING_STATUS_ACTIVE = "ACTIVE"
PROVISIONING_STATUS_DELETED = "DELETED"
PROVISIONING_STATUS_ERROR = "ERROR"
PROVISIONING_STATUS_PENDING_CREATE = "PENDING_CREATE"
PROVISIONING_STATUS_PENDING_UPDATE = "PENDING_UPDATE"
PROVISIONING_STATUS_PENDING_DELETE = "PENDING_DELETE"

OPERATING_STATUS_ONLINE = "ONLINE"
OPERATING_STATUS_OFFLINE = "OFFLINE"
OPERATING_STATUS_ERROR = "ERROR"
OPERATING_STATUS_NO_MONITOR = "NO_MONITOR"
