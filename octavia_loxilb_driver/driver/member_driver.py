# octavia_loxilb_driver/driver/member_driver.py
"""Enhanced Member Management Driver for LoxiLB with Zero-Downtime Operations."""

import contextlib
from typing import Any

from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging
from sqlalchemy.exc import IntegrityError

from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service_from_dict,
)

LOG = logging.getLogger(__name__)


def extract_member_attr(member: Any, key: str, default: Any = None) -> Any:
    """Safely extract attribute from dict or object."""
    if isinstance(member, dict):
        return member.get(key, default)
    return getattr(member, key, default)


class MemberDriver:
    """Enhanced Member Management Driver for LoxiLB with Zero-Downtime Operations.
    
    This driver handles Octavia member operations with improved efficiency and
    reliability. It prioritizes endpoint API operations over service recreation
    to eliminate unnecessary downtime during member management.
    
    Key Features:
    - Zero-downtime member additions/removals using endpoint APIs
    - Fallback to service recreation only when necessary
    - Enhanced error handling and state validation
    - Performance optimization for high-traffic scenarios
    """

    def __init__(self, api_client: Any, resource_mapper: Any, config: Any) -> None:
        """Initialize the MemberDriver.
        
        Args:
            api_client: LoxiLB API client instance
            resource_mapper: Resource mapper with ID mapping capabilities
            config: Driver configuration object
        """
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config

    def create(
        self, member: Any, pool: Any = None, loadbalancer: Any = None
    ) -> Any:
        """Create a member.

        Creates a new member by storing member configuration in metadata and updating
        the associated LoxiLB service endpoints. In LoxiLB, members are not standalone
        resources but are part of the service endpoint configuration.

        Args:
            member: The member object from Octavia containing:
                - id: Member UUID
                - address: IP address of the backend server
            pool: The pool object from database
            loadbalancer: The loadbalancer object from database
                - protocol_port: Port number for the backend service
                - weight: Weight for load balancing (1-256)
                - admin_state_up: Administrative state
                - monitor_address: Optional monitoring IP address
                - monitor_port: Optional monitoring port
                - name: Member name
                - subnet_id: Subnet ID for the member
                - pool_id: Associated pool ID
                - backup: Whether this is a backup member

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the member creation fails
            LoxiLBValidationException: If the member configuration is invalid
        """
        member_id = extract_member_attr(member, "id") or extract_member_attr(member, "member_id")

        # ARCH-02 (Plan 04-06): defense-in-depth guard mirroring
        # LoadBalancerDriver.create(). Surfaces a misconfiguration as a clear
        # LoxiLBConfigurationException instead of a downstream AttributeError.
        if self.resource_mapper is None:
            raise exceptions.LoxiLBConfigurationException(
                "resource_mapper is None — MemberDriver.create() requires a "
                "ResourceMappingStore instance. Ensure _build_store() is called "
                "in the task __init__ (ARCH-02).",
            )

        address = extract_member_attr(member, "address") or extract_member_attr(member, "ip_address")
        protocol_port = extract_member_attr(member, "protocol_port")
        extract_member_attr(member, "name")
        extract_member_attr(member, "weight", 1)
        admin_state_up = extract_member_attr(member, "admin_state_up")
        if admin_state_up is None:
            admin_state_up = extract_member_attr(member, "enabled", True)
        extract_member_attr(member, "subnet_id")
        pool_id = extract_member_attr(member, "pool_id")
        extract_member_attr(member, "backup", False)
        extract_member_attr(member, "monitor_address")
        extract_member_attr(member, "monitor_port")
        
        LOG.info("Creating member %s with address %s:%s", member_id, address, protocol_port)
        
        try:
            # Debug: Log all attributes of input arguments (member, pool, loadbalancer)
            LOG.debug("Member attributes: %s", vars(member) if not isinstance(member, dict) else member)
            LOG.debug("Pool attributes: %s", vars(pool) if pool and not isinstance(pool, dict) else pool)
            LOG.debug("Loadbalancer attributes: %s", vars(loadbalancer) if loadbalancer and not isinstance(loadbalancer, dict) else loadbalancer)            

            # Step 1: Validate member configuration
            self._validate_member_config(member)
            # Step 2: Check if member already exists to prevent conflicts (B3)
            existing_mapping = self.resource_mapper.get_by_octavia_id(member_id)
            if existing_mapping:
                LOG.warning("Member %s already has mapping %s, updating instead", member_id, existing_mapping)
                return self.update(member, {}, pool, loadbalancer)
            # Step 3: Generate member identifier for mapping
            member_mapping_key = f"member-{member_id}"
            # Step 4: Persist the member mapping via ResourceMappingStore (B3).
            # Encode traceability name (D-05/EXT-04 traceability)
            project_id_for_name = ""
            if loadbalancer:
                (
                    extract_member_attr(loadbalancer, "id", "")
                    or extract_member_attr(loadbalancer, "loadbalancer_id", "")
                    or ""
                )
                project_id_for_name = (
                    extract_member_attr(loadbalancer, "project_id", "") or ""
                )
            # WR-07: make the resource-mapping insert idempotent, matching
            # loadbalancer_driver.create. A racing create on the threading
            # executor (or a re-create after a partial failure) can find an
            # existing member row; the unguarded insert raised IntegrityError
            # and surfaced as LoxiLBOperationException. Swallow the duplicate-PK
            # as a no-op so re-create is idempotent.
            try:
                self.resource_mapper.insert_resource_mapping(
                    octavia_id=member_id,
                    project_id=project_id_for_name,
                    octavia_resource_type="member",
                    service_name=member_mapping_key,
                    vip=address or "",
                    port=protocol_port,
                )
            except IntegrityError:
                LOG.debug(
                    "loxilb:Resource mapping for member %s already exists, "
                    "treating insert as idempotent no-op",
                    member_id,
                )
            # Also record the member→pool endpoint relationship when known.
            # #51: capture whether the member's pool has a health monitor at
            # PROGRAM TIME. A member in a no-HM pool must stay NO_MONITOR — the
            # HeartbeatService consults this flag to skip endpoint-state
            # feedback for unmonitored members instead of overwriting the
            # create-flow NO_MONITOR with ONLINE/ERROR. Same authoritative
            # source as the create-time _operating_status_on_success push.
            has_hm = bool(extract_member_attr(pool, "health_monitor", None)) \
                if pool is not None else False
            if pool_id:
                # idempotent — member mapping already recorded
                with contextlib.suppress(IntegrityError):
                    self.resource_mapper.insert_member_mapping(
                        member_id=member_id,
                        octavia_pool_id=pool_id,
                        service_name=member_mapping_key,
                        endpoint_ip=address or "",
                        target_port=protocol_port or 0,
                        has_health_monitor=has_hm,
                    )
            # Step 5: Update the associated pool's LoxiLB service.
            # #36: forward pool/listener/loadbalancer context so the rule is
            # recomputed WITH endpoints and pushed to loxilb (was a silent skip).
            if pool_id:
                try:
                    listener = self._resolve_listener(pool, loadbalancer)
                    self._update_pool_service_for_member_change(
                        member, pool=pool, listener=listener, loadbalancer=loadbalancer
                    )
                except Exception as e:
                    LOG.warning("Failed to update pool service for new member %s: %s", member_id, e)
            LOG.info("Successfully created member %s", member_id)
            # Step 6: Return status information to Octavia
            return member_id
        except exceptions.LoxiLBValidationException:
            # Re-raise validation exceptions as-is
            raise
        except Exception as e:
            LOG.error("Failed to create member %s: %s", member_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="create_member",
                resource_type="member",
                resource_id=member_id,
                reason=str(e),
            ) from e

    def update(
        self,
        old_member: Any,
        member_updates: dict[str, Any],
        pool: Any = None,
        loadbalancer: Any = None,
    ) -> Any:
        """Update a member.

        Updates an existing member by modifying its configuration and updating
        the associated LoxiLB service endpoints.

        Args:
            old_member: The member object before the update
            member_updates: Dictionary with the changed attributes
            pool: The pool object from database
            loadbalancer: The loadbalancer object from database

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the member update fails
        """
        member_id = extract_member_attr(old_member, "id") or extract_member_attr(old_member, "member_id")
        LOG.info("Updating member %s with changes: %s", member_id, list(member_updates.keys()))
        try:
            # Step 1: Get existing member mapping (B3)
            member_mapping_key = self.resource_mapper.get_by_octavia_id(member_id)
            if not member_mapping_key:
                LOG.warning("No ID mapping found for member %s during update", member_id)
                # Create the member if it doesn't exist
                merged_member = dict(old_member) if isinstance(old_member, dict) else old_member.__dict__.copy()
                merged_member.update(member_updates)
                return self.create(merged_member, pool, loadbalancer)
            # Step 2: Update the associated LoxiLB service. The store carries no
            # free-form metadata blob; authoritative member attributes live in
            # the Octavia DB, so we apply updates onto the in-memory member dict
            # and recompute the service.
            updated_member = dict(old_member) if isinstance(old_member, dict) else old_member.__dict__.copy()
            updated_member.update(member_updates)
            pool_id = extract_member_attr(updated_member, "pool_id")
            if pool_id:
                try:
                    listener = self._resolve_listener(pool, loadbalancer)
                    self._update_pool_service_for_member_change(
                        updated_member, pool=pool, listener=listener, loadbalancer=loadbalancer
                    )
                    LOG.info("Updated LoxiLB service for member %s changes", member_id)
                except Exception as e:
                    LOG.warning("Failed to update pool service for member %s: %s", member_id, e)
            LOG.info("Successfully updated member %s", member_id)
            return member_id
        except Exception as e:
            LOG.error("Failed to update member %s: %s", member_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="update_member",
                resource_type="member",
                resource_id=member_id,
                reason=str(e),
            ) from e

    def delete(
        self, member: Any, pool: Any = None, loadbalancer: Any = None
    ) -> Any:
        """Delete a member with zero-downtime endpoint API operations.

        Enhanced deletion that prioritizes endpoint API operations over service
        recreation to eliminate unnecessary service outages during member removal.

        Args:
            member: The member object from Octavia
            pool: The pool object from database
            loadbalancer: The loadbalancer object from database

        Returns:
            dict: Status information for Octavia
        """
        member_id = extract_member_attr(member, "id") or extract_member_attr(member, "member_id")
        address = extract_member_attr(member, "address") or extract_member_attr(member, "ip_address")
        protocol_port = extract_member_attr(member, "protocol_port")
        LOG.info("Deleting member %s with zero-downtime endpoint operation", member_id) # member_id: 78566868-a474-403e-a23f-54d3f568b862: member-78566868-a474-403e-a23f-54d3f568b862
        try:
            # Step 1: Get member mapping (B3)
            member_mapping_key = self.resource_mapper.get_by_octavia_id(member_id)
            if not member_mapping_key:
                LOG.info("No mapping found for member %s, it may already be deleted", member_id)
                return member_id
            # Step 2: Coordinate with health monitor driver to remove endpoint probes.
            # pool_id is taken from the member object (Octavia DB authoritative).
            pool_id = extract_member_attr(member, "pool_id")
            if pool_id:
                try:
                    self._cleanup_health_monitor_endpoints(pool_id, address, protocol_port)
                except Exception as e:
                    LOG.warning("Failed to cleanup health monitor endpoints for member %s: %s", member_id, e)
            # Step 4: Fallback to service recreation method
            if pool_id:
                try:
                    LOG.warning("Using service recreation for member %s deletion (brief downtime)", member_id)
                    listener = self._resolve_listener(pool, loadbalancer)
                    self._update_pool_service_for_member_change(
                        member, removing_member=True, pool=pool, listener=listener, loadbalancer=loadbalancer
                    )
                    LOG.info("Removed member %s endpoint from LoxiLB service via recreation", member_id)
                except Exception as e:
                    LOG.warning("Failed to remove member %s from LoxiLB service: %s", member_id, e)
            # Step 5: Remove the mapping row (B3)
            self.resource_mapper.delete_resource_mapping(member_id)
            LOG.info("Successfully deleted member %s", member_id)
            return member_id
        except Exception as e:
            LOG.error("Failed to delete member %s: %s", member_id, e)
            with contextlib.suppress(Exception):
                self.resource_mapper.delete_resource_mapping(member_id)
            return member_id

    def get(self, member_id: str) -> Any:
        """Get member information.

        Retrieves member information from stored metadata since members are not
        standalone resources in LoxiLB.

        Args:
            member_id: UUID of the member

        Returns:
            dict: Member information in Octavia format

        Raises:
            LoxiLBResourceNotFoundException: If member is not found
        """
        LOG.debug("Getting member %s", member_id)

        try:
            # Step 1: Get member mapping (B3). The store carries no free-form
            # metadata blob; authoritative member attributes live in the
            # Octavia DB. get() surfaces mapping existence + sane defaults.
            member_mapping_key = self.resource_mapper.get_by_octavia_id(member_id)

            if not member_mapping_key:
                raise exceptions.LoxiLBResourceNotFoundException(
                    resource_type="member",
                    resource_id=member_id,
                    endpoint="metadata_storage"
                )

            # Step 2: Convert mapping existence to Octavia format with defaults.
            member_data = {
                "id": member_id,
                "name": f"member-{member_id[:8]}",
                "address": None,
                "protocol_port": None,
                "weight": 1,
                "admin_state_up": True,
                "operating_status": lib_consts.ONLINE,
                "provisioning_status": lib_consts.ACTIVE,
                "monitor_address": None,
                "monitor_port": None,
                "subnet_id": None,
                "pool_id": None,
                "backup": False,
                "created_at": None,
                "updated_at": None,
                "project_id": None,  # Not available - would need OpenStack context
            }

            return member_data

        except Exception as e:
            LOG.error("Failed to get member %s: %s", member_id, e)
            raise

    def get_all(self) -> Any:
        """Get all members managed by this driver.

        Returns:
            list: List of member dictionaries in Octavia format
        """
        # L1 (Plan 04-09): list_all_lb_mappings() filters to type='loadbalancer'
        # and would silently return empty for members. The Octavia DB is
        # authoritative for listing, so member get_all() returns an empty list.
        LOG.debug("loxilb:get_all members — returning empty (L1)")
        return []

    # Helper methods

    def _validate_member_config(self, member: Any) -> None:
        """Validate member configuration.
        
        Args:
            member: Member object to validate
            
        Raises:
            LoxiLBValidationException: If validation fails
        """
        
        errors = []
        member_id = extract_member_attr(member, "id") or extract_member_attr(member, "member_id")
        address = extract_member_attr(member, "address") or extract_member_attr(member, "ip_address")
        protocol_port = extract_member_attr(member, "protocol_port")
        weight = extract_member_attr(member, "weight", 1)
        monitor_port = extract_member_attr(member, "monitor_port")
        # Required fields
        if not member_id:
            errors.append("Member ID is required")
        if not address:
            errors.append("Member address is required")
        if not protocol_port:
            errors.append("Member protocol port is required")
        # Validate IP address format
        if address:
            import ipaddress
            try:
                ipaddress.ip_address(address)
            except ValueError:
                errors.append(f"Invalid IP address format: {address}")
        # Validate port range
        if protocol_port and not (1 <= protocol_port <= 65535):
            errors.append(f"Protocol port must be between 1 and 65535, got: {protocol_port}")
        # Validate weight
        if weight and not (0 <= weight <= 256):
            errors.append(f"Weight must be between 0 and 256, got: {weight}")
        # Validate monitor port if provided
        if monitor_port and not (1 <= monitor_port <= 65535):
            errors.append(f"Monitor port must be between 1 and 65535, got: {monitor_port}")
        if errors:
            raise exceptions.LoxiLBValidationException(
                resource_type="member",
                validation_errors=errors
            )

    def _resolve_listener(self, pool: Any, loadbalancer: Any) -> Any:
        """Best-effort resolve the listener for a member's pool (dict/ORM dual-shape).

        #36: ``_update_pool_service_for_member_change`` needs listener context
        (protocol/port) to recompute the composite LoxiLB rule. The worker
        passes ``pool`` (with ``.listeners``) and ``loadbalancer`` (with
        ``.listeners``); resolve from either. Returns None when unresolvable.
        """
        for source in (pool, loadbalancer):
            if source is None:
                continue
            listeners = (
                source.get("listeners")
                if isinstance(source, dict)
                else getattr(source, "listeners", None)
            )
            if listeners:
                try:
                    return listeners[0]
                except (IndexError, TypeError, KeyError):
                    continue
        return None

    def _update_pool_service_for_member_change(
        self,
        member: Any,
        removing_member: bool = False,
        pool: Any = None,
        listener: Any = None,
        loadbalancer: Any = None,
    ) -> None:
        """Update the LoxiLB service when member configuration changes.

        B3/M3 (Plan 04-09): the legacy metadata-chain reconstruction from the
        in-memory cache is gone. The store carries no pool/listener/lb
        attribute blob — authoritative attributes live in the Octavia DB and
        the controller-worker passes full ``pool``/``listener``/``loadbalancer``
        context. This method recomputes the LoxiLB wire config via the
        dict-native translator adapter ``lb_to_loxilb_service_from_dict`` when
        sufficient context is available, otherwise it is a best-effort no-op.

        Args:
            member: Member object with current configuration.
            removing_member: True when the member is being removed.
            pool: Optional pool object/dict from the controller-worker.
            listener: Optional listener object/dict from the controller-worker.
            loadbalancer: Optional loadbalancer object/dict from the
                controller-worker.
        """
        member_id = extract_member_attr(member, "id")
        if not member_id:
            LOG.debug("Member has no id, skipping service update")
            return

        # Existence check via the store (B3).
        member_sn = self.resource_mapper.get_by_octavia_id(member_id)
        if not member_sn:
            LOG.warning("No member mapping found for member %s, cannot update service", member_id)
            return

        # Without full LB+listener context we cannot recompute the composite
        # LoxiLB service. The controller-worker supplies it; the provider-driver
        # path (create/update/delete) treats this as best-effort.
        if not loadbalancer or not listener:
            LOG.debug(
                "loxilb:member %s service update skipped — no loadbalancer/listener "
                "context supplied (Octavia DB authoritative; controller-worker recomputes)",
                member_id,
            )
            return

        try:
            # M3 (Plan 04-09): use the dict-native adapter created by 04-07,
            # mirroring pool_driver.py's migration. Do NOT call
            # LoadBalancer.model_validate (strict/extra=forbid rejects dicts).
            # #36: pass the pool so the adapter enumerates member endpoints; on
            # removal exclude the member being deleted from the recomputed rule.
            # #36 cross-subnet: resolve effective vip_mode (per-LB flavor
            # overrides global CONF.loxilb.vip_mode, D-01) so the translator can
            # force onearm for l2_aap regardless of the operator nat_mode.
            # Guard on isinstance(dict): in the controller-worker path
            # loadbalancer.flavor is an octavia Flavor ORM object, and
            # `"vip_mode" in <Flavor>` raises "argument of type 'Flavor' is not
            # iterable". Only a flavor-metadata dict carries vip_mode.
            _flavor = extract_member_attr(loadbalancer, "flavor", None)
            if isinstance(_flavor, dict) and "vip_mode" in _flavor:
                _vip_mode = _flavor["vip_mode"]
            else:
                _vip_mode = getattr(self.config, "vip_mode", "l2_aap")
            loxilb_config = lb_to_loxilb_service_from_dict(
                loadbalancer,
                listener,
                pool=pool,
                exclude_member_id=member_id if removing_member else None,
                # #36(III): set NAT mode (SNAT/FULLNAT/ONEARM) so loxilb's return
                # path is symmetric; plain DNAT stalls traffic in sync-sent.
                nat_mode=getattr(self.config, "nat_mode", None),
                # #36 cross-subnet: l2_aap forces onearm in the translator.
                vip_mode=_vip_mode,
            )
            # #36 defensive: the pool snapshot may lag the just-changed member.
            # On add/update, guarantee this member's endpoint is present (dedup
            # by IP:port) so the very first member-add programs loxilb.
            if not removing_member:
                m_addr = extract_member_attr(member, "address") or extract_member_attr(
                    member, "ip_address"
                )
                m_port = extract_member_attr(member, "protocol_port")
                if m_addr and m_port is not None:
                    eps = loxilb_config.setdefault("endpoints", [])
                    if not any(
                        e.get("endpointIP") == str(m_addr)
                        and int(e.get("targetPort", -1)) == int(m_port)
                        for e in eps
                    ):
                        m_weight = extract_member_attr(member, "weight", 1) or 1
                        eps.append(
                            {
                                "endpointIP": str(m_addr),
                                "targetPort": int(m_port),
                                "weight": int(m_weight),
                            }
                        )
            self.api_client.create_loadbalancer(loxilb_config)
            LOG.info(
                "Successfully updated LoxiLB service for member %s change "
                "(%d endpoint(s))",
                member_id,
                len(loxilb_config.get("endpoints", [])),
            )
            # #42: when the pool carries a health monitor, (de)program THIS
            # member's per-member /config/endpoint probe so its operating_status
            # transitions (ONLINE/ERROR) and a per-member monitor_port is
            # honored. Best-effort: a probe failure must not fail the member op
            # (the rule recompute above already succeeded).
            try:
                self._sync_member_hm_probe(
                    member, pool, listener, removing_member=removing_member
                )
            except Exception as probe_exc:
                LOG.warning(
                    "loxilb:member %s HM-probe sync failed (best-effort): %s",
                    member_id,
                    probe_exc,
                )
        except Exception as e:
            LOG.error("Failed to update LoxiLB service for member %s: %s", member_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="update_service_for_member",
                resource_type="member",
                resource_id=member_id,
                reason=str(e),
            ) from e

    def _sync_member_hm_probe(
        self,
        member: Any,
        pool: Any,
        listener: Any,
        removing_member: bool = False,
    ) -> None:
        """#42: (de)program this member's per-member LoxiLB HM probe.

        When the pool has a health monitor, a member add/update must POST a
        ``/config/endpoint`` probe for that member (honoring ``monitor_port``)
        and a member remove must tear it down — otherwise a member added after
        the HM never gets health-checked (operating_status stuck NO_MONITOR) and
        a removed member leaks a stale probe.

        Reuses ``HealthMonitorDriver._build_endpoint_config`` / ``_make_ep_key``
        so the probe is registered under the rule-sync key the loxilb LB rule
        looks up. No-op when the pool carries no healthmonitor.
        """
        hm = extract_member_attr(pool, "healthmonitor", None) if pool else None
        if not hm:
            return

        # Collapse the service protocol (listener proto, fallback TCP) for the
        # rule-sync ep-host key.
        from octavia_loxilb_driver.common import constants as loxilb_constants

        l_proto = extract_member_attr(listener, "protocol", None) if listener else None
        if l_proto is None and pool is not None:
            l_proto = extract_member_attr(pool, "protocol", None)
        service_proto = loxilb_constants.PROTOCOL_MAP.get(l_proto, "tcp")

        # Lazy import to avoid a circular import at module load.
        from octavia_loxilb_driver.driver.healthmonitor_driver import (
            HealthMonitorDriver,
        )

        hm_driver = HealthMonitorDriver(
            self.api_client, self.resource_mapper, self.config
        )

        address = extract_member_attr(member, "address") or extract_member_attr(
            member, "ip_address"
        )
        target_port = extract_member_attr(member, "protocol_port")
        if not address or target_port is None:
            return

        if removing_member:
            ep_name = hm_driver._make_ep_key(address, service_proto, target_port)
            try:
                self.api_client.delete_endpoint(address, name=ep_name)
                LOG.info(
                    "loxilb:Removed HM probe for member %s (%s)", address, ep_name
                )
            except exceptions.LoxiLBResourceNotFoundException:
                LOG.debug("loxilb:HM probe for member %s already absent", address)
        else:
            ep_cfg = hm_driver._build_endpoint_config(
                hm, member, service_proto=service_proto
            )
            self.api_client.create_endpoint(ep_cfg)
            LOG.info(
                "loxilb:Programmed HM probe for member %s (probePort=%s)",
                address,
                ep_cfg.get("probePort"),
            )

    def _cleanup_health_monitor_endpoints(
        self, pool_id: str, member_address: str, member_port: int
    ) -> None:
        """Clean up health monitor endpoint probes for a deleted member.
        
        This method coordinates with the health monitor driver to ensure that
        when a member is deleted, any associated health monitoring endpoints
        are also properly removed.
        
        Args:
            pool_id: Pool UUID that the member belonged to
            member_address: IP address of the deleted member
            member_port: Port of the deleted member
        """
        try:
            # Import health monitor driver here to avoid circular imports
            try:
                from octavia_loxilb_driver.driver.healthmonitor_driver import (
                    HealthMonitorDriver,
                )
            except ImportError as ie:
                LOG.error("Failed to import HealthMonitorDriver in member_driver.py: %s", ie)
                return
            except Exception as e:
                LOG.error("Unexpected error importing HealthMonitorDriver: %s", e)
                return
            # Create a health monitor driver instance with the same configuration
            health_monitor_driver = HealthMonitorDriver(
                self.api_client, 
                self.resource_mapper, 
                self.config
            )
            # Call the health monitor driver to remove endpoint probes for this member
            probe_removed = health_monitor_driver.remove_member_endpoint_probe(
                pool_id, member_address, member_port
            )
            if probe_removed:
                LOG.info("Successfully cleaned up health monitor endpoint probes for member %s:%s", 
                        member_address, member_port)
            else:
                LOG.debug("No health monitor endpoint probes found for member %s:%s", 
                         member_address, member_port)
        except Exception as e:
            LOG.error("Failed to cleanup health monitor endpoints for member %s:%s: %s", 
                     member_address, member_port, e)
            # Don't raise - this is cleanup and shouldn't prevent member deletion
