# octavia_loxilb_driver/driver/healthmonitor_driver.py
"""Endpoint-based Health Monitor Management Driver for LoxiLB."""

import contextlib
from typing import Any

import octavia_lib.api.drivers.exceptions as driver_exceptions
from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging
from sqlalchemy.exc import IntegrityError

from octavia_loxilb_driver.common import constants, exceptions
from octavia_loxilb_driver.common.utils import _make_service_name

LOG = logging.getLogger(__name__)

# General-purpose attribute extraction function
def _get_attr(obj: Any, key: str, default: Any = None) -> Any:
    """Safely extract attribute from dict or object."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _get_max_retries(hm: Any, default: int = 0) -> Any:
    """Read the HM 'max retries up' threshold across both object shapes.

    Bug #20: the controller-worker path passes octavia's SERVER-side
    ``data_models.HealthMonitor``, whose field is ``rise_threshold``. The
    octavia-LIB provider object (inline provider_driver path) instead exposes
    ``max_retries``. ``delay``/``timeout``/``type`` happen to share names, but
    max-retries does not — reading only ``max_retries`` returned the default 0
    on the worker path and tripped the "between 1 and 10" validation for a
    perfectly valid HM. Prefer the lib name, fall back to the server name.
    """
    val = _get_attr(hm, "max_retries", None)
    if val is None:
        val = _get_attr(hm, "rise_threshold", None)
    return default if val is None else val


def _get_max_retries_down(hm: Any, default: int = 0) -> Any:
    """Read the HM 'max retries down' threshold across both object shapes.

    Bug #20: octavia-lib uses ``max_retries_down``; the server data_model uses
    ``fall_threshold``.
    """
    val = _get_attr(hm, "max_retries_down", None)
    if val is None:
        val = _get_attr(hm, "fall_threshold", None)
    return default if val is None else val

def get_healthmonitor_id(healthmonitor: Any) -> Any:
    """Extract ID from healthmonitor object or dict.
    
    Args:
        healthmonitor: Healthmonitor object or dict
        
    Returns:
        str: Healthmonitor ID
    """
    return _get_attr(healthmonitor, "id") or _get_attr(healthmonitor, "healthmonitor_id")


class HealthMonitorDriver:
    """Endpoint-based Health Monitor Management Driver for LoxiLB.
    
    This driver handles Octavia health monitor operations by managing LoxiLB endpoint
    configurations for health monitoring. Each health monitor creates endpoint probes
    for all pool members, allowing per-member health status tracking.
    """

    def __init__(self, api_client: Any, resource_mapper: Any, config: Any) -> None:
        """Initialize the HealthMonitorDriver.
        
        Args:
            api_client: LoxiLB API client instance
            resource_mapper: Resource mapper with ID mapping capabilities
            config: Driver configuration object
        """
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config

    def create(
        self, healthmonitor: Any, members: Any = None, service_proto: str = "tcp"
    ) -> Any:
        """Create a health monitor.

        Creates a health monitor by storing configuration in metadata and creating
        LoxiLB endpoint probes for all members in the associated pool.

        #42: ``members`` is the live pool-member list supplied by the controller
        worker (the Octavia DB is authoritative for membership; the mapping
        store carries no member blob). ``service_proto`` is the LoxiLB-collapsed
        service protocol (tcp/udp/sctp) used to build the rule-sync ep-host key
        ``makeEPKey(ip, service_proto, target_port)`` — this is the ONLY key the
        loxilb rule-sync (``syncEPHostState2Rule``) looks up, so the probe MUST
        be registered under it even when the probe itself runs on a per-member
        ``monitor_port``.

        Args:
            healthmonitor: The health monitor object or dictionary from Octavia containing:
                - id: Health monitor UUID
                - type: Health check type (HTTP, HTTPS, TCP, UDP_CONNECT, PING)
                - delay: Interval between health checks
                - timeout: Timeout for each health check
                - max_retries: Number of retries before marking unhealthy
                - max_retries_down: Number of retries before marking down (optional)
                - http_method: HTTP method for HTTP checks (GET, POST, etc.)
                - url_path: URL path for HTTP checks
                - expected_codes: Expected HTTP status codes
                - name: Human-readable name (optional)
                - admin_state_up: Administrative state (True/False)
                - pool_id: Associated pool UUID
        
        Returns:
            dict: Health monitor status information

        Raises:
            UnsupportedOptionError: If configuration options are not supported
            DriverError: If health monitor creation fails
        """
        try:
            healthmonitor_id = get_healthmonitor_id(healthmonitor)
            LOG.info(f"Creating health monitor: {healthmonitor_id}")

            # ARCH-02 (Plan 04-06): defense-in-depth guard mirroring
            # LoadBalancerDriver.create(). Surfaces a misconfiguration as a clear
            # LoxiLBConfigurationException instead of a downstream AttributeError.
            if self.resource_mapper is None:
                raise exceptions.LoxiLBConfigurationException(
                    "resource_mapper is None — HealthMonitorDriver.create() requires "
                    "a ResourceMappingStore instance. Ensure _build_store() is called "
                    "in the task __init__ (ARCH-02).",
                )

            # Validate health monitor configuration
            self._validate_healthmonitor(healthmonitor)

            # B3 (Plan 04-09): persist the mapping via ResourceMappingStore.
            # Encode traceability name (D-05/EXT-04 traceability): derive from pool's LB context.
            # At the HM tier the LB UUID is not directly available, so we use the pool_id as
            # the lb_id token to maintain a unique, traceable name per sub-resource.
            pool_id_for_name = _get_attr(healthmonitor, "pool_id") or ""
            hm_project_id = _get_attr(healthmonitor, "project_id", "") or ""
            hm_type_str = _get_attr(healthmonitor, "type")
            service_name = _make_service_name(
                hm_project_id, pool_id_for_name, suffix="healthmonitor"
            )
            self.resource_mapper.insert_resource_mapping(
                octavia_id=healthmonitor_id,
                project_id=hm_project_id,
                octavia_resource_type="healthmonitor",
                service_name=service_name,
                original_protocol=hm_type_str,
            )

            # Get pool members to create endpoint probes (#42: live members
            # supplied by the worker; store carries no member blob).
            pool_id = _get_attr(healthmonitor, "pool_id")

            pool_members = self._get_pool_members(pool_id, members=members)

            # Create endpoint probes for all pool members
            endpoints_created = []
            for member in pool_members:
                m_addr = _get_attr(member, "address") or _get_attr(member, "ip_address")
                try:
                    endpoint_config = self._build_endpoint_config(
                        healthmonitor, member, service_proto=service_proto
                    )
                    self.api_client.create_endpoint(endpoint_config)
                    endpoints_created.append(m_addr)
                    LOG.debug(f"Created endpoint probe for member {m_addr}")
                except Exception as e:
                    LOG.warning(f"Failed to create endpoint probe for member {m_addr}: {e}")
                    # Continue with other members

            result = {
                'id': healthmonitor_id,
                'operating_status': lib_consts.ONLINE,
                'provisioning_status': lib_consts.ACTIVE
            }
            
            LOG.info(f"Successfully created health monitor {healthmonitor_id} with {len(endpoints_created)} endpoint probes")
            return result
            
        except driver_exceptions.UnsupportedOptionError:
            LOG.error(f"Unsupported health monitor configuration: {healthmonitor_id}")
            raise
        except exceptions.LoxiLBConfigurationException:
            # ARCH-02 guard: surface misconfiguration as-is, not re-wrapped.
            raise
        except Exception as e:
            LOG.error(f"Failed to create health monitor {healthmonitor_id}: {e}")
            raise driver_exceptions.DriverError(
                user_fault_string="Health monitor creation failed",
                operator_fault_string=f"Health monitor creation failed: {e}",
            ) from e

    def update(
        self,
        healthmonitor: Any,
        update_dict: dict[str, Any],
        members: Any = None,
        service_proto: str = "tcp",
    ) -> Any:
        """Update a health monitor.

        Updates the health monitor configuration by updating stored metadata
        and recreating endpoint probes with new configuration.

        #42: ``members``/``service_proto`` as in ``create`` — the worker supplies
        the live member list and the collapsed service protocol so probes are
        re-programmed under the rule-sync ep-host key.

        Args:
            healthmonitor: Current health monitor object or dictionary from Octavia
            update_dict: Dictionary with the changed attributes

        Returns:
            dict: Health monitor status information

        Raises:
            UnsupportedOptionError: If configuration options are not supported  
            DriverError: If health monitor update fails
        """
        try:
            healthmonitor_id = get_healthmonitor_id(healthmonitor)
            LOG.info(f"Updating health monitor: {healthmonitor_id} with changes: {update_dict.keys()}")
            
            # Create updated healthmonitor by applying update_dict
            updated_healthmonitor = self._apply_updates(healthmonitor, update_dict)
            
            # Validate health monitor configuration
            self._validate_healthmonitor(updated_healthmonitor)

            # B3 (Plan 04-09): existence check via the store.
            existing_sn = self.resource_mapper.get_by_octavia_id(healthmonitor_id)
            if existing_sn is None:
                raise driver_exceptions.DriverError(
                    user_fault_string="Health monitor not found",
                    operator_fault_string=f"Health monitor {healthmonitor_id} not found",
                )

            # Delete existing endpoint probes (re-derive endpoints from current
            # members) then re-create with the new HM config (#42).
            existing_members = self._get_pool_members(
                _get_attr(updated_healthmonitor, "pool_id"), members=members
            )
            self._delete_endpoint_probes(
                healthmonitor_id,
                {
                    "endpoints_created": [
                        (_get_attr(m, "address") or _get_attr(m, "ip_address"))
                        for m in existing_members
                    ]
                },
                members=existing_members,
                service_proto=service_proto,
            )

            # Get current pool members
            pool_id = _get_attr(updated_healthmonitor, "pool_id")

            pool_members = self._get_pool_members(pool_id, members=members)

            # Create new endpoint probes
            endpoints_created = []
            for member in pool_members:
                m_addr = _get_attr(member, "address") or _get_attr(member, "ip_address")
                try:
                    endpoint_config = self._build_endpoint_config(
                        updated_healthmonitor, member, service_proto=service_proto
                    )
                    self.api_client.create_endpoint(endpoint_config)
                    endpoints_created.append(m_addr)
                    LOG.debug(f"Updated endpoint probe for member {m_addr}")
                except Exception as e:
                    LOG.warning(f"Failed to update endpoint probe for member {m_addr}: {e}")

            # M1 (Plan 04-09): idempotent re-mark of the store mapping. The PK
            # already exists from create(); a duplicate INSERT raises
            # IntegrityError, which we swallow (the update path does not change
            # the mapping identity).
            hm_type_str = _get_attr(updated_healthmonitor, "type")
            hm_project_id = _get_attr(updated_healthmonitor, "project_id", "") or ""
            pool_id_for_name = _get_attr(updated_healthmonitor, "pool_id") or ""
            # mapping already exists — idempotent update (M1)
            with contextlib.suppress(IntegrityError):
                self.resource_mapper.insert_resource_mapping(
                    octavia_id=healthmonitor_id,
                    project_id=hm_project_id,
                    octavia_resource_type="healthmonitor",
                    service_name=_make_service_name(
                        hm_project_id, pool_id_for_name, suffix="healthmonitor"
                    ),
                    original_protocol=hm_type_str,
                )

            result = {
                'id': healthmonitor_id,
                'operating_status': lib_consts.ONLINE,
                'provisioning_status': lib_consts.ACTIVE
            }

            LOG.info(f"Successfully updated health monitor {healthmonitor_id}")
            return result

        except driver_exceptions.UnsupportedOptionError:
            LOG.error(f"Unsupported health monitor configuration: {healthmonitor_id}")
            raise
        except driver_exceptions.DriverError:
            raise
        except Exception as e:
            LOG.error(f"Failed to update health monitor {healthmonitor_id}: {e}")
            raise driver_exceptions.DriverError(
                user_fault_string="Health monitor update failed",
                operator_fault_string=f"Health monitor update failed: {e}",
            ) from e

    def delete(
        self, healthmonitor: Any, members: Any = None, service_proto: str = "tcp"
    ) -> Any:
        """Delete a health monitor.

        Deletes the health monitor by removing all endpoint probes and
        cleaning up stored metadata.

        #42: ``members``/``service_proto`` let the worker pass the live member
        list so each member's ep-host probe is torn down (idempotent, no leak).

        Args:
            healthmonitor: Health monitor object or dictionary to delete

        Returns:
            dict: Health monitor status information

        Raises:
            DriverError: If health monitor deletion fails
        """
        try:
            healthmonitor_id = get_healthmonitor_id(healthmonitor)
            LOG.info(f"Deleting health monitor: {healthmonitor_id}")

            # B3 (Plan 04-09): existence check via the store.
            existing_sn = self.resource_mapper.get_by_octavia_id(healthmonitor_id)

            if existing_sn is not None:
                # Delete endpoint probes (derive endpoints from current members)
                pool_id = _get_attr(healthmonitor, "pool_id")
                pool_members = self._get_pool_members(pool_id, members=members)
                self._delete_endpoint_probes(
                    healthmonitor_id,
                    {
                        "endpoints_created": [
                            (_get_attr(m, "address") or _get_attr(m, "ip_address"))
                            for m in pool_members
                        ]
                    },
                    members=pool_members,
                    service_proto=service_proto,
                )

                # Remove the mapping row
                self.resource_mapper.delete_resource_mapping(healthmonitor_id)

            result = {
                'id': healthmonitor_id,
                'operating_status': lib_consts.OFFLINE,
                'provisioning_status': lib_consts.DELETED
            }
            
            LOG.info(f"Successfully deleted health monitor {healthmonitor_id}")
            return result
            
        except Exception as e:
            LOG.error(f"Failed to delete health monitor {healthmonitor_id}: {e}")
            raise driver_exceptions.DriverError(
                user_fault_string="Health monitor deletion failed",
                operator_fault_string=f"Health monitor deletion failed: {e}",
            ) from e

    def get(self, healthmonitor_id: str) -> Any:
        """Get health monitor status.

        Retrieves the current status of a health monitor by checking stored
        metadata and associated endpoint states.

        Args:
            healthmonitor_id: Health monitor UUID

        Returns:
            dict: Health monitor status information

        Raises:
            DriverError: If health monitor retrieval fails
        """
        try:
            LOG.debug(f"Getting health monitor: {healthmonitor_id}")

            # B3 (Plan 04-09): existence check via the store. The store carries
            # no free-form metadata blob; authoritative attributes live in the
            # Octavia DB. get() surfaces mapping existence + a sane default
            # operating status.
            existing_sn = self.resource_mapper.get_by_octavia_id(healthmonitor_id)
            if existing_sn is None:
                raise driver_exceptions.DriverError(
                    user_fault_string="Health monitor not found",
                    operator_fault_string=f"Health monitor {healthmonitor_id} not found",
                )

            # Default operating status (LoxiLB endpoint probes are best-effort).
            operating_status = self._determine_operating_status({})

            result = {
                'id': healthmonitor_id,
                'operating_status': operating_status,
                'provisioning_status': lib_consts.ACTIVE,
            }

            LOG.debug(f"Retrieved health monitor {healthmonitor_id}: {operating_status}")
            return result

        except driver_exceptions.DriverError:
            raise
        except Exception as e:
            LOG.error(f"Failed to get health monitor {healthmonitor_id}: {e}")
            raise driver_exceptions.DriverError(
                user_fault_string="Health monitor retrieval failed",
                operator_fault_string=f"Health monitor retrieval failed: {e}",
            ) from e

    def get_all(self) -> Any:
        """Get all health monitors.

        Retrieves the status of all health monitors managed by this driver.

        Returns:
            list: List of health monitor status information

        Raises:
            DriverError: If health monitor retrieval fails
        """
        try:
            # L1 (Plan 04-09): list_all_lb_mappings() filters to
            # type='loadbalancer' and would silently return empty for
            # healthmonitors. The Octavia DB is authoritative for listing, so
            # HM get_all() returns an empty list (not needed by the Octavia
            # provider contract).
            LOG.debug("loxilb:get_all health monitors — returning empty (L1)")
            return []

        except Exception as e:
            LOG.error(f"Failed to get all health monitors: {e}")
            raise driver_exceptions.DriverError(
                user_fault_string="Health monitor retrieval failed",
                operator_fault_string=f"Health monitor retrieval failed: {e}",
            ) from e

    def get_stats(self, healthmonitor_id: str) -> Any:
        """Get health monitor statistics.

        Args:
            healthmonitor_id: Health monitor UUID

        Returns:
            dict: Health monitor statistics

        Raises:
            UnsupportedOptionError: Stats not supported for endpoint-based monitoring
        """
        LOG.warning(f"Health monitor stats not supported for endpoint-based monitoring: {healthmonitor_id}")
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string="Health monitor statistics not supported",
            operator_fault_string="Health monitor statistics not supported for endpoint-based monitoring",
        )

    def _validate_healthmonitor(self, healthmonitor: Any) -> None:
        """Validate health monitor configuration.

        Args:
            healthmonitor: Health monitor object to validate

        Raises:
            UnsupportedOptionError: If configuration is not supported
        """
        # Check if health monitor type is supported
        hm_type = None
        hm_type = _get_attr(healthmonitor, "type")
            
        if hm_type not in constants.ENDPOINT_PROBE_TYPE_MAP:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=f"Unsupported health monitor type: {hm_type}",
                operator_fault_string=f"LoxiLB does not support health monitor type: {hm_type}",
            )

        # Validate timing parameters
        delay = 0
        timeout = 0
        max_retries = 0

        delay = _get_attr(healthmonitor, "delay", 0)
        timeout = _get_attr(healthmonitor, "timeout", 0)
        max_retries = _get_max_retries(healthmonitor, 0)  # bug #20

        if delay < 1:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string="Health monitor delay must be at least 1 second",
                operator_fault_string="LoxiLB requires health monitor delay >= 1s",
            )

        if timeout < 1:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string="Health monitor timeout must be at least 1 second",
                operator_fault_string="LoxiLB requires health monitor timeout >= 1s",
            )

        # Bug #26: do NOT reject timeout >= delay. Octavia (and the
        # octavia-tempest gate) accept any timeout <= delay, so rejecting with
        # a 403 fails valid HMs and flips the LB to ERROR. LoxiLB's probe wants
        # timeout < interval, so the driver CLAMPS the probe timeout at build
        # time (see _build_endpoint_config) instead of refusing the request.

        if max_retries < 1 or max_retries > 10:
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string="Health monitor max_retries must be between 1 and 10",
                operator_fault_string="LoxiLB requires health monitor max_retries in [1, 10]",
            )

        # Validate HTTP-specific parameters
        if hm_type in [lib_consts.HEALTH_MONITOR_HTTP, lib_consts.HEALTH_MONITOR_HTTPS]:
            http_method = None
            http_method = _get_attr(healthmonitor, "http_method", None)

            if http_method:
                allowed_methods = ['GET', 'POST', 'PUT', 'HEAD', 'OPTIONS']
                if http_method not in allowed_methods:
                    raise driver_exceptions.UnsupportedOptionError(
                        user_fault_string=f"Unsupported HTTP method: {http_method}",
                        operator_fault_string=f"LoxiLB does not support HTTP method: {http_method}",
                    )

        healthmonitor_id = get_healthmonitor_id(healthmonitor)
        LOG.debug(f"Health monitor validation passed: {healthmonitor_id}")

    def _build_healthmonitor_metadata(self, healthmonitor: Any) -> dict[str, Any]:
        """Build metadata dictionary for health monitor.

        Args:
            healthmonitor: Health monitor object

        Returns:
            dict: Health monitor metadata
        """
        healthmonitor_id = get_healthmonitor_id(healthmonitor)
        
        # Extract basic attributes
        hm_type = None
        delay = 0
        timeout = 0
        max_retries = 0
        max_retries_down = 0
        http_method = None
        url_path = None
        expected_codes = None
        admin_state_up = True
        
        hm_type = _get_attr(healthmonitor, "type", None)
        delay = _get_attr(healthmonitor, "delay", 0)
        timeout = _get_attr(healthmonitor, "timeout", 0)
        max_retries = _get_max_retries(healthmonitor, 0)  # bug #20
        max_retries_down = _get_max_retries_down(healthmonitor, max_retries)  # bug #20
        http_method = _get_attr(healthmonitor, "http_method", "GET")
        url_path = _get_attr(healthmonitor, "url_path", "/")
        expected_codes = _get_attr(healthmonitor, "expected_codes", "200")
        admin_state_up = _get_attr(healthmonitor, "admin_state_up", True)
        
        # Build metadata
        metadata = {
            'id': healthmonitor_id,
            'type': hm_type,
            'delay': delay,
            'timeout': timeout,
            'max_retries': max_retries,
            'max_retries_down': max_retries_down,
            'admin_state_up': admin_state_up,
            'endpoints_created': []
        }
        
        # Add HTTP-specific fields if applicable
        if hm_type in [lib_consts.HEALTH_MONITOR_HTTP, lib_consts.HEALTH_MONITOR_HTTPS]:
            metadata.update({
                'http_method': http_method,
                'url_path': url_path,
                'expected_codes': expected_codes
            })
            
        return metadata

    @staticmethod
    def _make_ep_key(host_name: str, service_proto: str, target_port: int) -> str:
        """Build the LoxiLB rule-sync ep-host key: ``<ip>_<probeType>_<port>``.

        #42: loxilb ``syncEPHostState2Rule`` looks up endpoint liveness via
        ``IsEPHostActive(makeEPKey(ip, serviceProtoType, targetPort))`` — the
        endpoint MUST be registered under exactly this key (via the EndPoint
        ``name`` field) for the rule to observe the probe result, even when the
        probe itself runs on a different per-member ``monitor_port``. Mirrors
        ``makeEPKey`` in loxilb rules.go.
        """
        return f"{host_name}_{service_proto}_{int(target_port)}"

    def _build_endpoint_config(
        self, healthmonitor: Any, member: Any, service_proto: str = "tcp"
    ) -> dict[str, Any]:
        """Build a LoxiLB ``/config/endpoint`` (EndPoint schema) probe config.

        #42: the prior implementation emitted a NON-EXISTENT loxilb schema
        (``address``/``port``/nested ``probe``); the real loxilb EndPoint body
        is ``{hostName, name, probeType, probePort, probeReq, probeResp,
        probeDuration, inactiveReTries}`` (swagger ``EndPoint``). Because
        ``_get_pool_members`` returned [] before #42, this malformed body was
        never POSTed, so the bug was latent.

        The probe is registered under ``name = makeEPKey(ip, service_proto,
        target_port)`` so the loxilb rule-sync observes it, while ``probePort``
        honors the per-member ``monitor_port`` (else the data port). This is the
        ONLY way to honor a per-member monitor_port (e.g. tempest member2 9999).

        Args:
            healthmonitor: Health monitor object/dict.
            member: Pool member dict/object (address/protocol_port/monitor_port).
            service_proto: LoxiLB-collapsed service protocol (tcp/udp/sctp) for
                the rule-sync key.

        Returns:
            dict: LoxiLB EndPoint wire body.
        """
        hm_type = _get_attr(healthmonitor, "type", None)
        delay = _get_attr(healthmonitor, "delay", 0) or 0
        # UPTAKE-02 / D-05: LoxiLB inactiveReTries == inActTryThr == failures
        # before an endpoint goes DOWN == Octavia max_retries_down (the
        # down-count), NOT max_retries (the up-count, bug #20's concern). Both
        # probe paths source max_retries_down so they cannot disagree.
        max_retries_down = _get_max_retries_down(healthmonitor, 0)
        http_method = _get_attr(healthmonitor, "http_method", "GET") or "GET"
        url_path = _get_attr(healthmonitor, "url_path", "/") or "/"
        expected_codes = _get_attr(healthmonitor, "expected_codes", "200")

        # Map Octavia HM type -> LoxiLB probe type (#35 underscore-canonical).
        probe_type = constants.ENDPOINT_PROBE_TYPE_MAP.get(hm_type, "tcp")

        address = _get_attr(member, "address") or _get_attr(member, "ip_address")
        target_port = int(_get_attr(member, "protocol_port"))
        monitor_port = _get_attr(member, "monitor_port", None)
        probe_port = int(monitor_port) if monitor_port else target_port

        # Bug #26: clamp probe duration strictly below the interval (min 1s) so
        # any octavia-valid HM (timeout <= delay) maps to a valid loxilb probe.
        # LoxiLB probeDuration is in SECONDS.
        probe_duration = max(delay - 1, 1) if delay else 1

        endpoint_config = {
            # name == the rule-sync lookup key so loxilb observes this probe
            # even though it runs on monitor_port (#42).
            "name": self._make_ep_key(address, service_proto, target_port),
            "hostName": str(address),
            "probeType": probe_type,
            "probePort": probe_port,
            "probeDuration": probe_duration,
            "inactiveReTries": int(max_retries_down) if max_retries_down else 0,
        }

        if probe_type in ("http", "https"):
            endpoint_config["probeReq"] = f"{http_method} {url_path}"
            if expected_codes is not None:
                endpoint_config["probeResp"] = str(expected_codes)

        return endpoint_config

    def _delete_endpoint_probes(
        self,
        healthmonitor_id: str,
        metadata: dict[str, Any],
        members: Any = None,
        service_proto: str = "tcp",
    ) -> int:
        """Delete all endpoint probes for a health monitor.

        #42: tears down each member's ep-host keyed on the rule-sync key
        ``makeEPKey(ip, service_proto, target_port)`` (the EndPoint ``name``),
        matching how ``_build_endpoint_config`` registered it. Idempotent — a
        404 (already absent) is swallowed.

        Args:
            healthmonitor_id: Health monitor UUID.
            metadata: dict with ``endpoints_created`` (list of member IPs).
            members: live member list (for target-port -> key derivation).
            service_proto: collapsed service protocol for the key.

        Returns:
            int: Number of endpoints deleted.
        """
        endpoints_deleted = 0
        # Map IP -> target_port so the delete key matches the create key.
        port_by_ip = {}
        for m in members or []:
            ip = _get_attr(m, "address") or _get_attr(m, "ip_address")
            if ip is not None:
                port_by_ip[ip] = int(_get_attr(m, "protocol_port"))

        if "endpoints_created" in metadata:
            for endpoint_address in metadata["endpoints_created"]:
                if endpoint_address is None:
                    continue
                try:
                    target_port = port_by_ip.get(endpoint_address)
                    endpoint_name = (
                        self._make_ep_key(endpoint_address, service_proto, target_port)
                        if target_port is not None
                        else None
                    )
                    # CR-04: delete keyed on the endpoint IP path param; pass the
                    # probe name (rule-sync key) so loxilb removes the exact ep.
                    self.api_client.delete_endpoint(
                        endpoint_address, name=endpoint_name
                    )
                    endpoints_deleted += 1
                    LOG.debug(f"Deleted endpoint probe for {endpoint_address}")
                except exceptions.LoxiLBResourceNotFoundException:
                    LOG.debug(
                        f"Endpoint probe for {endpoint_address} already absent"
                    )
                except Exception as e:
                    LOG.warning(f"Failed to delete endpoint probe for {endpoint_address}: {e}")

        LOG.debug(f"Deleted {endpoints_deleted} endpoint probes for health monitor {healthmonitor_id}")
        return endpoints_deleted

    def remove_member_endpoint_probe(
        self, pool_id: str, member_address: str, member_port: int
    ) -> bool:
        """Remove the LoxiLB endpoint probe for a single deleted member.

        CR-02 (Plan 04 gap-closure): this method was dropped during the store
        migration but is still invoked by
        ``MemberDriver._cleanup_health_monitor_endpoints`` on every member
        delete. Without it the call raised ``AttributeError`` (swallowed by the
        caller), so the probe for a removed backend was never torn down,
        leaking stale probes against an IP that no longer serves traffic.

        The pool's health monitor id is not directly available at the member
        tier, so the probe is keyed by the member IP (which is the LoxiLB
        DELETE path parameter — see CR-04). The probe name encodes the HM id
        when known, but member-delete cleanup only has the IP/port, so we issue
        a best-effort delete keyed on the IP.

        Args:
            pool_id: Pool UUID the member belonged to (mapping existence check).
            member_address: IP address of the deleted member.
            member_port: Port of the deleted member.

        Returns:
            bool: True if a delete was attempted, False if no mapping/IP.
        """
        if not member_address:
            LOG.debug(
                "loxilb:remove_member_endpoint_probe: no member address for "
                "pool %s, nothing to remove",
                pool_id,
            )
            return False

        # Existence check via the store — if the pool has no mapping there is
        # nothing this driver owns to clean up.
        pool_sn = self.resource_mapper.get_by_octavia_id(pool_id)
        if pool_sn is None:
            LOG.debug(
                "loxilb:remove_member_endpoint_probe: no mapping for pool %s, "
                "skipping probe removal for %s:%s",
                pool_id,
                member_address,
                member_port,
            )
            return False

        try:
            # CR-02/CR-04: key the DELETE on the member IP; pass the probe
            # port (when known) so LoxiLB can disambiguate per-port probes.
            self.api_client.delete_endpoint(
                member_address, probe_port=member_port
            )
            LOG.info(
                "loxilb:Removed endpoint probe for member %s:%s (pool %s)",
                member_address,
                member_port,
                pool_id,
            )
            return True
        except exceptions.LoxiLBResourceNotFoundException:
            LOG.debug(
                "loxilb:Endpoint probe for member %s:%s already absent",
                member_address,
                member_port,
            )
            return True

    def _apply_updates(
        self, healthmonitor: Any, update_dict: dict[str, Any]
    ) -> Any:
        """Apply updates from update_dict to healthmonitor object.
        
        This method handles both dictionary and object types for healthmonitor.
        
        Args:
            healthmonitor: Current health monitor object or dictionary
            update_dict: Dictionary with the changed attributes
            
        Returns:
            dict: Updated health monitor dictionary
        """
        # Create a copy of the healthmonitor to avoid modifying the original
        if isinstance(healthmonitor, dict):
            # For dictionary type, create a new dictionary with updates
            updated_healthmonitor = {**healthmonitor, **update_dict}
        else:
            # For object type, convert to dictionary and apply updates
            updated_healthmonitor = {}
            # Copy all attributes from the object to the dictionary
            for attr in dir(healthmonitor):
                if not attr.startswith('_') and not callable(getattr(healthmonitor, attr)):
                    updated_healthmonitor[attr] = getattr(healthmonitor, attr)
            # Apply updates from update_dict
            updated_healthmonitor.update(update_dict)
            
        return updated_healthmonitor
        
    def _determine_operating_status(self, metadata: dict[str, Any]) -> Any:
        """Determine health monitor operating status from endpoint states.

        Args:
            metadata: Health monitor metadata

        Returns:
            str: Operating status (ONLINE, OFFLINE, ERROR)
        """
        # Default to ONLINE if no endpoints or all endpoints are healthy
        return lib_consts.ONLINE

    def _get_pool_members(self, pool_id: str, members: Any = None) -> list[Any]:
        """Get all members for a pool.

        #42: the Octavia DB is authoritative for membership and the mapping
        store carries no member blob, so the controller worker supplies the
        live member list via ``members``. When ``members`` is provided it is
        returned as-is (normalised to a list); otherwise [] (the listener/HM
        path before members exist, or a caller that has no live list). This
        replaces the prior always-[] stub (root cause: zero probes programmed).

        Args:
            pool_id: Pool UUID (used only for diagnostic logging).
            members: live member list supplied by the worker, or None.

        Returns:
            list: List of pool member dicts/objects (possibly empty).
        """
        if members is None:
            LOG.debug(
                "loxilb:_get_pool_members pool=%s no live members supplied "
                "(returning [])",
                pool_id,
            )
            return []
        return list(members)
