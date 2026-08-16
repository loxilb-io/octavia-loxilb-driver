# octavia_loxilb_driver/driver/listener_driver.py
"""Enhanced Listener Management Driver for LoxiLB with State Reconciliation."""

from typing import Any

from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging

from octavia_loxilb_driver.common import exceptions, utils
from octavia_loxilb_driver.common.state_reconciler import StateReconciler
from octavia_loxilb_driver.common.utils import _make_service_name
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service_from_dict,
)

LOG = logging.getLogger(__name__)

# General-purpose attribute extraction function
def _get_attr(obj: Any, key: str, default: Any = None) -> Any:
    """Safely extract attribute from dict or object."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)

class ListenerDriver:
    """Enhanced Listener Management Driver for LoxiLB with State Reconciliation.
    
    This driver handles Octavia listener operations by managing LoxiLB load balancer
    services. It includes critical fixes for the architectural mismatch between
    Octavia's granular resource model and LoxiLB's composite service model.
    
    Key Features:
    - Cascade delete detection and reconciliation
    - State consistency validation
    - Comprehensive logging of architectural impacts
    - Automatic cleanup of orphaned resources
    """
    
    @staticmethod
    def get_loadbalancer(listener: Any) -> Any:
        """Extract loadbalancer from listener object or dict.
        
        Args:
            listener: Listener object or dict
            
        Returns:
            Loadbalancer object or dict with ID
        """
        # For dictionary type
        # Use extract_attr to get loadbalancer or loadbalancer_id
        loadbalancer = _get_attr(listener, "loadbalancer", None)
        if not loadbalancer:
            lb_id = _get_attr(listener, "loadbalancer_id", None)
            if lb_id:
                LOG.info("Creating loadbalancer dict from ID: %s", lb_id)
                loadbalancer = {"id": lb_id}

        if loadbalancer is None:            
            LOG.warning("No loadbalancer found in listener")

        return loadbalancer

    def __init__(self, api_client: Any, resource_mapper: Any, config: Any) -> None:
        """Initialize the ListenerDriver.
        
        Args:
            api_client: LoxiLB API client instance
            resource_mapper: Resource mapper with ID mapping capabilities
            config: Driver configuration object
        """
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config
        # Initialize state reconciler for architectural mismatch handling
        self.state_reconciler = StateReconciler(resource_mapper, api_client)

    def create(self, listener: Any, loadbalancer: Any) -> Any:
        """Create a listener.

        Creates a new listener by setting up a LoxiLB load balancer service.
        The listener defines the frontend (VIP, port, protocol) of the load balancer.

        Args:
            listener: The listener object from Octavia containing:
                - id: Listener UUID
                - protocol: HTTP/HTTPS/TCP/UDP/TERMINATED_HTTPS/PROXY
                - protocol_port: Port number (1-65535)
                - default_pool: Associated pool (optional)
                - admin_state_up: Administrative state
                - connection_limit: Maximum connections (-1 for unlimited)
                - default_tls_container_ref: TLS certificate reference
                - sni_container_refs: SNI certificate references
                - insert_headers: Headers to insert
                - name: Listener name
                - description: Listener description
            loadbalancer: The loadbalancer object from Octavia containing:
                - id: LoadBalancer UUID
                - vip: VIP object with ip_address

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the listener creation fails
            LoxiLBValidationException: If the listener configuration is invalid
        """
        # Handle both dictionary and object types
        listener_id = _get_attr(listener, "id") or _get_attr(listener, "listener_id")
        protocol = _get_attr(listener, "protocol")
        protocol_port = _get_attr(listener, "protocol_port")

        # ARCH-02 (Plan 04-06): defense-in-depth guard mirroring
        # LoadBalancerDriver.create(). Surfaces a misconfiguration as a clear
        # LoxiLBConfigurationException instead of a downstream AttributeError.
        if self.resource_mapper is None:
            raise exceptions.LoxiLBConfigurationException(
                "resource_mapper is None — ListenerDriver.create() requires a "
                "ResourceMappingStore instance. Ensure _build_store() is called "
                "in the task __init__ (ARCH-02).",
            )

        LOG.info("Creating listener %s on protocol %s:%s",
                listener_id, 
                protocol, 
                protocol_port)

        try:
            # Step 1: Validate listener configuration
            self._validate_listener_config(listener)

            # Step 2: Get the pool information (may be None for TCP listeners without pool)
            pool = _get_attr(listener, "default_pool", None)

            # Step 3: Generate deterministic ID and service key for tracking
            external_ip = self._get_vip_address(loadbalancer)
            port = _get_attr(listener, "protocol_port")
            protocol = _get_attr(listener, "protocol", "HTTP").upper()

            # Generate deterministic ID for LoxiLB service key
            loxilb_service_key = utils.get_loxilb_service_key(
                external_ip, port, utils.map_octavia_protocol_to_loxilb(protocol)
            )

            # Step 4: Check if listener already exists to prevent conflicts
            existing_mapping = self.resource_mapper.get_by_octavia_id(listener_id)

            if existing_mapping:
                LOG.warning("Listener %s already has mapping %s, updating instead",
                           listener_id, existing_mapping)
                # If listener exists, perform update operation instead
                return self.update(listener, {}, loadbalancer)

            # Step 5: Create LoxiLB load balancer service
            # #36 cross-subnet: resolve effective vip_mode (per-LB flavor
            # overrides global CONF.loxilb.vip_mode, D-01) + operator nat_mode so
            # the translator forces onearm for l2_aap.
            # NOTE: only a flavor-metadata DICT carries vip_mode. In the
            # controller-worker path loadbalancer.flavor is an octavia Flavor ORM
            # object (not a dict) — `"vip_mode" in <Flavor>` raises "argument of
            # type 'Flavor' is not iterable", failing every A/S-flavored listener
            # create. Guard the membership test on isinstance(dict).
            _flavor = _get_attr(loadbalancer, "flavor", None)
            if isinstance(_flavor, dict) and "vip_mode" in _flavor:
                _vip_mode = _flavor["vip_mode"]
            else:
                _vip_mode = getattr(self.config, "vip_mode", "l2_aap")
            loxilb_lb_config = lb_to_loxilb_service_from_dict(
                loadbalancer,
                listener,
                nat_mode=getattr(self.config, "nat_mode", None),
                vip_mode=_vip_mode,
            )

            # Step 5a: Encode traceability name (D-05/EXT-04 traceability)
            lb_id_for_name = _get_attr(loadbalancer, "id", None) or ""
            project_id_for_name = _get_attr(loadbalancer, "project_id", "") or ""
            if "serviceArguments" in loxilb_lb_config:
                loxilb_lb_config["serviceArguments"]["name"] = _make_service_name(
                    project_id_for_name, lb_id_for_name, suffix="listener"
                )
            
            # Check if we're using a placeholder pool
            if isinstance(pool, dict) and pool.get('is_placeholder', False):
                LOG.info(f"Using placeholder pool configuration for listener {listener_id}")
                
                # For placeholder pools, we need to modify the LoxiLB config to create a valid service
                # that doesn't actually route traffic to any backends
                if 'serviceArguments' in loxilb_lb_config:
                    # Set the mode to 'dnat' which doesn't require real backends
                    loxilb_lb_config['serviceArguments']['mode'] = 'dnat'
                    
                    # Set a dummy endpoint that won't be used but satisfies the API requirements
                    if 'endpoints' not in loxilb_lb_config or not loxilb_lb_config.get('endpoints'):
                        loxilb_lb_config['endpoints'] = [{
                            'name': f'placeholder-endpoint-{listener_id}',
                            'ip': '127.0.0.1',  # Loopback address as placeholder
                            'port': 9999,       # Arbitrary port
                            'weight': 1
                        }]

            # Apply listener-specific configuration
            admin_state_up = _get_attr(listener, "admin_state_up", True)
            _get_attr(listener, "name", None)
            _get_attr(listener, "description", None)
            _get_attr(listener, "connection_limit", None)
            _get_attr(listener, "default_tls_container_ref", None)

            self._apply_listener_config(loxilb_lb_config, listener)

            # Step 7: Create the service in LoxiLB — but ONLY when the rule carries
            # at least one endpoint. LoxiLB rejects any rule POST with zero
            # endpoints ("endpoints-range error", loxinet/rules.go:2108): a LoxiLB
            # service is VIP:port + >=1 endpoint (the composite model). A listener
            # created before its pool/members — the standard Octavia order
            # (listener -> pool -> member) that the manual guide documents — has no
            # endpoints yet, so DEFER the POST. The rule is created when the first
            # member is added (member_driver._update_pool_service_for_member_change
            # -> create_loadbalancer, an upsert keyed on VIP:port:proto). We still
            # record the mapping and return ACTIVE below, so the control-plane
            # object exists and member-add can recompose it. This mirrors
            # LB-create, which likewise does not POST a rule until endpoints exist.
            _endpoints = loxilb_lb_config.get("endpoints") or []
            if _endpoints:
                self.api_client.create_loadbalancer(loxilb_lb_config)
            else:
                LOG.info(
                    "loxilb: listener %s has no endpoints yet (no pool/members) — "
                    "deferring LoxiLB rule POST until first member add (composite "
                    "model; avoids LoxiLB endpoints-range error)",
                    listener_id,
                )

            # Step 8: Store ID mapping for future operations (ARCH-02/EXT-01:
            # ResourceMappingStore replaces the legacy in-memory mapping cache).
            self.resource_mapper.insert_resource_mapping(
                octavia_id=listener_id,
                project_id=project_id_for_name,
                octavia_resource_type="listener",
                service_name=loxilb_service_key,
                vip=external_ip,
                port=port,
                original_protocol=protocol,
            )

            LOG.info("Successfully created listener %s with LoxiLB service %s",
                    listener_id, loxilb_service_key)

            # Step 9: Return status information to Octavia
            return {
                "status": {
                    "id": listener_id,
                    "provisioning_status": lib_consts.ACTIVE,
                    "operating_status": lib_consts.ONLINE if admin_state_up else lib_consts.OFFLINE
                }
            }

        except exceptions.LoxiLBValidationException:
            # Re-raise validation exceptions as-is
            raise
        except Exception as e:
            LOG.error("Failed to create listener %s: %s", listener_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="create_listener",
                resource_type="listener",
                resource_id=listener_id,
                reason=str(e),
            ) from e

    def update(
        self, old_listener: Any, listener_updates: dict[str, Any], loadbalancer: Any
    ) -> Any:
        """Update a listener.

        Updates an existing listener by modifying the LoxiLB load balancer service.
        Handles various update scenarios including admin state changes, protocol
        changes, and configuration updates.

        Args:
            old_listener: The listener object before the update
            listener_updates: Dictionary with the changed attributes
            loadbalancer: The loadbalancer object from Octavia

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the listener update fails
        """
        # bug #34: the controller-worker task passes the Octavia ORM Listener
        # OBJECT, but this driver's update path (and create()) use the
        # dict-merge contract ({**old_listener, **listener_updates}). ORM objects
        # are neither .get()-able nor **-spreadable, so coerce to a plain dict of
        # the attributes create() consumes. _get_attr already tolerates both, so
        # this is safe whether the caller passes a dict or an object.
        if not isinstance(old_listener, dict):
            old_listener = {
                attr: _get_attr(old_listener, attr)
                for attr in (
                    "id", "listener_id", "loadbalancer_id", "name", "description",
                    "protocol", "protocol_port", "admin_state_up",
                    "connection_limit", "default_pool", "default_pool_id",
                    "default_tls_container_ref", "sni_container_refs",
                    "insert_headers",
                )
            }
        listener_id = old_listener.get("id") or old_listener.get("listener_id")
        LOG.info("Updating listener %s with changes: %s", listener_id, listener_updates.keys())

        try:
            # Step 1: Get existing LoxiLB service mapping
            loxilb_service_key = self.resource_mapper.get_by_octavia_id(listener_id)

            if not loxilb_service_key:
                LOG.warning("No ID mapping found for listener %s during update", listener_id)
                # Try to recover mapping or treat as new creation
                if self._should_create_on_missing_mapping(old_listener, listener_updates):
                    return self.create({**old_listener, **listener_updates}, loadbalancer)
                else:
                    raise exceptions.LoxiLBResourceNotFoundException(
                        resource_type="listener",
                        resource_id=listener_id,
                        endpoint="LoxiLB"
                    )

            # Step 2: Handle admin state changes
            if "admin_state_up" in listener_updates:
                admin_state = listener_updates["admin_state_up"]
                if not admin_state:
                    # Disable listener by deleting the service
                    LOG.info("Disabling listener %s by deleting LoxiLB service", listener_id)
                    self.delete(old_listener)
                    return {
                        "status": {
                            "id": listener_id,
                            "provisioning_status": lib_consts.ACTIVE,
                            "operating_status": lib_consts.OFFLINE
                        }
                    }
                else:
                    # Re-enable listener by recreating the service
                    LOG.info("Re-enabling listener %s", listener_id)
                    # Remove existing mapping and recreate
                    self.resource_mapper.delete_resource_mapping(listener_id)
                    return self.create({**old_listener, **listener_updates}, loadbalancer)

            # Step 3: Handle configuration updates that require service recreation
            if self._requires_service_recreation(listener_updates):
                LOG.info("Listener %s updates require service recreation", listener_id)
                
                # Delete existing service
                self.delete(old_listener)
                
                # Create new service with updated configuration
                return self.create({**old_listener, **listener_updates}, loadbalancer)

            # Step 4: Handle updates that can be applied without recreation
            # For most listener updates, LoxiLB requires service recreation
            # This is because LoxiLB doesn't support in-place service updates
            LOG.info("Applying listener %s updates via service recreation", listener_id)
            self.delete(old_listener)
            return self.create({**old_listener, **listener_updates}, loadbalancer)

        except Exception as e:
            LOG.error("Failed to update listener %s: %s", listener_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="update_listener",
                resource_type="listener",
                resource_id=listener_id,
                reason=str(e),
            ) from e

    def delete(self, listener: Any) -> Any:
        """Delete a listener with cascade awareness and state reconciliation.

        CRITICAL: This method addresses the architectural mismatch between Octavia's
        granular resource model and LoxiLB's composite service model. When a listener
        is deleted in LoxiLB, it cascade deletes the entire service including pools,
        members, and health monitors.

        Args:
            listener: The listener object from Octavia

        Returns:
            dict: Status information for Octavia with reconciliation details
        """
        # Handle both dictionary and object types for listener parameter
        listener_id = _get_attr(listener, "id") or _get_attr(listener, "listener_id")
        LOG.info("Deleting listener %s with enhanced state reconciliation", listener_id)

        # STEP 1: CRITICAL - Identify dependent resources before deletion
        dependent_resources = {}
        reconciliation_summary = {}
        
        try:
            dependent_resources = self.state_reconciler.get_dependent_resources(listener)
            
            if dependent_resources:
                total_dependents = (
                    len(dependent_resources.get('pools', [])) +
                    len(dependent_resources.get('members', [])) +
                    len(dependent_resources.get('health_monitors', []))
                )
                
                LOG.warning(
                    "CASCADE DELETE WARNING: Deleting listener %s will cascade delete "
                    "%d dependent resources in LoxiLB: %s",
                    listener_id, total_dependents, dependent_resources
                )
        except Exception as e:
            LOG.warning("Failed to analyze dependencies for listener %s: %s", listener_id, e)
            # Continue with deletion even if dependency analysis fails

        try:
            # STEP 2: Validate pre-deletion state
            try:
                # validate_resource_consistency takes a single resource id (it
                # resolves the LoxiLB mapping for that id); the earlier
                # ('listener', listener_id) call passed one extra positional arg.
                consistency_check = self.state_reconciler.validate_resource_consistency(
                    listener_id
                )
                if not consistency_check['consistent']:
                    LOG.warning("Listener %s has inconsistent state before deletion: %s", 
                              listener_id, consistency_check['issues'])
            except Exception as e:
                LOG.warning("Failed to validate pre-deletion state for listener %s: %s", 
                          listener_id, e)

            # STEP 3: Get LoxiLB service mapping
            LOG.info("Looking up mapping for listener %s in delete method", listener_id)

            # Get mapping for this listener (ARCH-02/EXT-01: store-backed)
            loxilb_service_key = self.resource_mapper.get_by_octavia_id(listener_id)

            if not loxilb_service_key:
                LOG.warning("No mapping found for listener %s in delete method. This may indicate a mapping storage issue.", listener_id)

                # Even though we couldn't delete the actual resource, mark it as deleted
                # since there's no mapping to find it anyway
                return {
                    "status": {
                        "id": listener_id,
                        "provisioning_status": lib_consts.DELETED,
                        "operating_status": lib_consts.OFFLINE
                    }
                }
            
            # Continue with deletion since we found a mapping
            # STEP 4: Parse service key to get deletion parameters
            try:
                service_info = utils.parse_loxilb_service_key(loxilb_service_key)
                external_ip = service_info["external_ip"]
                port = service_info["port"]
                protocol = service_info["protocol"]
            except ValueError as e:
                LOG.error("Invalid service key format for listener %s: %s", listener_id, e)
                # Try alternative deletion method using listener data
                external_ip = self._get_vip_address(self.get_loadbalancer(listener))
                port = _get_attr(listener, "protocol_port")
                protocol_str = _get_attr(listener, "protocol", "HTTP")
                protocol = utils.map_octavia_protocol_to_loxilb(protocol_str)

            # STEP 5: Delete the LoxiLB service
            try:
                self.api_client.delete_loadbalancer_rule(external_ip, port, protocol)
                LOG.info("Successfully deleted LoxiLB service for listener %s", listener_id)
            except exceptions.LoxiLBResourceNotFoundException:
                LOG.info("LoxiLB service for listener %s was already deleted", listener_id)
            except Exception as e:
                LOG.warning("Failed to delete LoxiLB service for listener %s: %s", listener_id, e)
                # Continue with cleanup - don't fail the operation

            # STEP 6: CRITICAL - Reconcile cascade effects
            if dependent_resources:
                try:
                    reconciliation_summary = self.state_reconciler.reconcile_cascade_delete(
                        listener_id, dependent_resources
                    )
                    LOG.info("Cascade delete reconciliation completed: %s", reconciliation_summary)
                except Exception as e:
                    LOG.error("Failed to reconcile cascade delete for listener %s: %s", 
                             listener_id, e)
                    # Continue - don't fail the entire operation

            # STEP 7: Remove listener ID mapping (ARCH-02/EXT-01: store-backed)
            LOG.info("Removing ID mapping for listener %s with loxilb_service_key %s",
                    listener_id, loxilb_service_key)

            self.resource_mapper.delete_resource_mapping(listener_id)

            LOG.info("Successfully deleted listener %s with reconciliation", listener_id)
            
            result = {
                "status": {
                    "id": listener_id,
                    "provisioning_status": lib_consts.DELETED,
                    "operating_status": lib_consts.OFFLINE
                }
            }
            
            # Add reconciliation info for monitoring and debugging
            if reconciliation_summary:
                result['cascade_reconciliation'] = reconciliation_summary
                
            return result

        except Exception as e:
            # WR-01: merged the two except Exception blocks into one.
            # The second handler (previously at lines 521-532) was unreachable
            # dead code — Python only matches the first except clause.
            LOG.error("Enhanced listener deletion failed for %s: %s", listener_id, e)

            # Even if deletion fails, attempt reconciliation to prevent orphaned state
            if dependent_resources:
                try:
                    reconciliation_summary = self.state_reconciler.reconcile_cascade_delete(
                        listener_id, dependent_resources
                    )
                    LOG.info("Emergency reconciliation completed after deletion failure")
                except Exception as reconcile_error:
                    LOG.error("Failed emergency reconciliation: %s", reconcile_error)

            # Octavia expects delete to be idempotent, so we don't re-raise
            # But we still remove the mapping to prevent orphaned entries
            self.resource_mapper.delete_resource_mapping(listener_id)
            return {
                "status": {
                    "id": listener_id,
                    "provisioning_status": lib_consts.ERROR,
                    "operating_status": lib_consts.OFFLINE
                }
            }

    def get(self, listener_id: str) -> Any:
        """Get listener information.

        Retrieves listener information from LoxiLB and maps it back to Octavia format.

        Args:
            listener_id: UUID of the listener

        Returns:
            dict: Listener information in Octavia format

        Raises:
            LoxiLBResourceNotFoundException: If listener is not found
        """
        LOG.debug("Getting listener %s", listener_id)

        try:
            # Step 1: Get LoxiLB service mapping (ARCH-02/EXT-01: store-backed).
            # M4 behavioral change: the Octavia DB (via the store) is
            # authoritative. A missing mapping raises
            # LoxiLBResourceNotFoundException — there is NO LoxiLB-API recovery
            # fallback (the legacy recover_id_mappings_from_loxilb scan removed).
            loxilb_service_key = self.resource_mapper.get_by_octavia_id(listener_id)

            if not loxilb_service_key:
                raise exceptions.LoxiLBResourceNotFoundException(
                    resource_type="listener",
                    resource_id=listener_id,
                    endpoint="LoxiLB"
                )

            # Step 2: Get service information from LoxiLB
            service_info = utils.parse_loxilb_service_key(loxilb_service_key)
            loxilb_services = self.api_client.list_loadbalancers()

            # Find the specific service
            matching_service = None
            for service in loxilb_services:
                service_args = service.get("serviceArguments", {})
                if (service_args.get("externalIP") == service_info["external_ip"] and
                    service_args.get("port") == service_info["port"] and
                    service_args.get("protocol") == service_info["protocol"]):
                    matching_service = service
                    break

            if not matching_service:
                raise exceptions.LoxiLBResourceNotFoundException(
                    resource_type="listener",
                    resource_id=listener_id,
                    endpoint="LoxiLB"
                )

            # Step 3: Convert LoxiLB service to Octavia listener format.
            # ARCH-02/EXT-01: the store carries no free-form metadata blob;
            # authoritative listener attributes live in the Octavia DB. We
            # surface only what the LoxiLB service itself exposes.
            service_args = matching_service.get("serviceArguments", {})

            listener_data = {
                "id": listener_id,
                "name": service_args.get("name", f"listener-{listener_id[:8]}"),
                "description": "",
                "protocol": utils.map_loxilb_protocol_to_octavia(service_args.get("protocol", "tcp")),
                "protocol_port": service_args.get("port", 80),
                "connection_limit": service_args.get("connectionLimit", -1),
                "admin_state_up": True,
                "operating_status": lib_consts.ONLINE,
                "provisioning_status": lib_consts.ACTIVE,
                "created_at": None,
                "updated_at": None,
                "project_id": None,  # Not available - would need OpenStack context
                "default_pool_id": None,
                "loadbalancer_id": None,
                "default_tls_container_ref": None,
            }

            return listener_data

        except Exception as e:
            LOG.error("Failed to get listener %s: %s", listener_id, e)
            raise

    def get_all(self) -> Any:
        """Get all listeners managed by this driver.

        Returns:
            list: List of listener dictionaries in Octavia format
        """
        LOG.debug("Getting all listeners")

        # L1 NOTE (ARCH-02/EXT-01): list_all_lb_mappings() filters to
        # type='loadbalancer' only and returns silently empty for listeners.
        # Per-type listener enumeration from the store is not implemented; the
        # Octavia DB is authoritative for listing. Return an empty list.
        LOG.debug(
            "loxilb:listener get_all via store not yet implemented; "
            "returning empty list (Octavia DB is authoritative)"
        )
        return []

    def _update_listener_metadata(
        self, listener_id: str, updates: dict[str, Any]
    ) -> None:
        """Update listener metadata (ARCH-02/EXT-01: no-op shim).

        The legacy in-memory mapping cache carried free-form metadata blobs
        that this helper updated. The ResourceMappingStore carries no such
        blob — authoritative listener attributes live in the Octavia DB. This
        helper is retained as a no-op for call-site compatibility.

        Args:
            listener_id: Listener UUID
            updates: Dictionary of updates (ignored — DB is authoritative)
        """
        LOG.debug(
            "loxilb:_update_listener_metadata is a no-op for listener %s "
            "(store carries no metadata blob)", listener_id
        )

    # Helper methods

    # WR-04: _attempt_service_key_recovery was dead code (no caller) and
    # called self.api_client.list_services(), which does not exist on
    # LoxiLBAPIClient — an AttributeError-on-call hazard if ever wired.
    # Removed rather than rewritten; recovery is owned by get()/the store.

    def _reconcile_cascade_delete(self, listener_id: str) -> None:
        """Reconcile cascade delete effects.

        Args:
            listener_id (str): ID of the listener that was deleted

        Returns:
            None
        """
        # Implementation details omitted for brevity
        # This would handle cleaning up any resources that were cascade deleted
        pass
        
    def _validate_listener_config(self, listener: Any) -> None:
        """Validate listener configuration.
        
        Args:
            listener: Listener object to validate
            
        Raises:
            LoxiLBValidationException: If validation fails
        """
        errors = []

        # Required fields
        if isinstance(listener, dict):
            if not listener.get("id") and not listener.get("listener_id"):
                errors.append("Listener ID is required")
            if not listener.get("protocol"):
                errors.append("Listener protocol is required")
            if not listener.get("protocol_port"):
                errors.append("Listener protocol_port is required")
        else:
            if not getattr(listener, "id", getattr(listener, "listener_id", None)):
                errors.append("Listener ID is required")
            if not getattr(listener, "protocol", None):
                errors.append("Listener protocol is required")
            if not getattr(listener, "protocol_port", None):
                errors.append("Listener protocol_port is required")

        # Validate protocol
        protocol = _get_attr(listener, "protocol", "").upper()
            
        if protocol not in ["HTTP", "HTTPS", "TCP", "UDP", "TERMINATED_HTTPS", "PROXY", "SCTP"]:
            errors.append(f"Unsupported protocol: {protocol}")

        # Validate port
        port = _get_attr(listener, "protocol_port", None)
            
        if not port or not isinstance(port, int) or port < 1 or port > 65535:
            errors.append(f"Invalid port: {port}")

        # Validate TLS configuration
        protocol = _get_attr(listener, "protocol", "").upper()
        default_tls_container_ref = _get_attr(listener, "default_tls_container_ref", None)
            
        if protocol in ["HTTPS", "TERMINATED_HTTPS"] and not default_tls_container_ref:
            errors.append("TLS container reference required for HTTPS listeners")

        if errors:
            raise exceptions.LoxiLBValidationException(
                resource_type="listener",
                validation_errors=errors
            )

    def _get_vip_address(self, loadbalancer: Any) -> Any:
        """Extract VIP address from load balancer object.
        
        Args:
            loadbalancer: Load balancer object or dictionary
            
        Returns:
            str: VIP IP address
            
        Raises:
            LoxiLBValidationException: If VIP address not found
        """
        if not loadbalancer:
            LOG.error("No loadbalancer provided to _get_vip_address")
            raise exceptions.LoxiLBValidationException(
                resource_type="listener",
                validation_errors=["No load balancer associated with listener"]
            )

        # Log loadbalancer ID for tracking
        lb_id = None
        lb_id = _get_attr(loadbalancer, "id", None)
        
        LOG.info("Attempting to extract VIP address from loadbalancer: %s", lb_id)
        
        # Check if we only have a loadbalancer ID and no other information
        if isinstance(loadbalancer, dict) and len(loadbalancer) == 1 and "id" in loadbalancer:
            LOG.error("Only loadbalancer ID is available (%s), but no VIP information. "
                     "The driver needs access to the complete loadbalancer object.", lb_id)
            LOG.error("This is likely because the listener was created with only a loadbalancer_id "
                     "reference, but the driver needs the full loadbalancer object with VIP information.")
            LOG.error("To fix this issue, the provider driver should fetch the complete loadbalancer "
                     "object from the Octavia database before passing it to the listener driver.")
            raise exceptions.LoxiLBValidationException(
                resource_type="listener",
                validation_errors=[f"Incomplete loadbalancer information. Only ID ({lb_id}) is available, "
                                  f"but VIP address is required."]
            )
        
        # Try different ways to get VIP address (different API versions)
        vip_address = None               
        
        # Method 1: vip.ip_address
        vip = _get_attr(loadbalancer, "vip", None)
            
        if vip:
            vip_address = _get_attr(vip, "ip_address", None)
                
        # Method 2: vip_address directly
        if not vip_address:
            vip_address = _get_attr(loadbalancer, "vip_address", None)
                
        # Method 3: vip_subnet_id resolution (would require neutron client)
        if not vip_address:
            LOG.info("Checking for vip_subnet_id as last resort")
            vip_subnet_id = _get_attr(loadbalancer, "vip_subnet_id", None)
                
            if vip_subnet_id:
                LOG.warning("VIP address not provided, subnet ID found but neutron resolution not implemented")

        if not vip_address:
            LOG.error("Failed to find VIP address for loadbalancer: %s", lb_id)
            raise exceptions.LoxiLBValidationException(
                resource_type="listener",
                validation_errors=["Load balancer VIP address not found"]
            )

        LOG.info("Successfully extracted VIP address: %s from loadbalancer: %s", vip_address, lb_id)
        return vip_address

    def _apply_listener_config(
        self, loxilb_lb_config: dict[str, Any], listener: Any
    ) -> None:
        """Apply listener-specific configuration to LoxiLB service.
        
        Args:
            loxilb_lb_config: LoxiLB load balancer configuration to modify
            listener: Octavia listener object
        """
        service_args = loxilb_lb_config.get("serviceArguments", {})

        # Set listener-specific name only as a FALLBACK (WR-06). create() sets a
        # D-05/EXT-04 traceability name via _make_service_name() before calling
        # this method; unconditionally overwriting it clobbered the encoded
        # tenancy name before the service reached LoxiLB. Only fill in a default
        # when no name has been set yet.
        if not service_args.get("name"):
            listener_name = _get_attr(listener, "name") or f"listener-{_get_attr(listener, 'id', 'unknown')[:8]}"
            service_args["name"] = listener_name
        
        # Handle connection limits
        connection_limit = _get_attr(listener, "connection_limit", None)
            
        if connection_limit and connection_limit > 0:
            # LoxiLB doesn't have direct connection limit, but we can set it in service arguments
            service_args["connectionLimit"] = connection_limit
            
        # Handle TLS/SSL configuration
        protocol = _get_attr(listener, "protocol", "").upper()
        default_tls_container_ref = _get_attr(listener, "default_tls_container_ref", None)
            
        if protocol in ["HTTPS", "TERMINATED_HTTPS"] and default_tls_container_ref:
            service_args["tlsContainerRef"] = default_tls_container_ref
            # This is already handled above
                
        # Handle proxy protocol
        if protocol == "PROXY":
            service_args["proxyProtocol"] = True

    def _should_create_on_missing_mapping(
        self, listener: Any, updates: dict[str, Any]
    ) -> bool:
        """Determine if we should create a new service when mapping is missing.
        
        Args:
            listener: Listener object
            updates: Update dictionary
            
        Returns:
            bool: True if should create, False otherwise
        """
        # If admin_state_up is being set to True, create the service
        if updates.get("admin_state_up") is True:
            return True
            
        # If admin state is currently up, recreate
        return bool(listener.get("admin_state_up", True))

    def _requires_service_recreation(
        self, listener_updates: dict[str, Any]
    ) -> bool:
        """Check if updates require LoxiLB service recreation.
        
        Args:
            listener_updates: Dictionary of field updates
            
        Returns:
            bool: True if recreation required
        """
        # Most listener changes require recreation in LoxiLB
        recreation_fields = [
            "protocol",
            "protocol_port", 
            "default_tls_container_ref",
            "sni_container_refs",
            "connection_limit",
            "default_pool_id"
        ]
        
        return any(field in listener_updates for field in recreation_fields)
