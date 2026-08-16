# octavia_loxilb_driver/driver/pool_driver.py
"""Pool Management Driver for LoxiLB."""

import contextlib
import pprint
from typing import Any

from octavia_lib.common import constants as lib_consts
from oslo_log import log as logging
from sqlalchemy.exc import IntegrityError

from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.common.utils import _make_service_name
from octavia_loxilb_driver.driver.utils import type_utils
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

class PoolDriver:
    """
    Pool Management Driver for LoxiLB.

    This driver is now stateless and expects all resource relationships and metadata
    (listener, loadbalancer, etc.) to be passed explicitly via method arguments.
    The controller/worker is responsible for managing all resource relationships,
    collecting necessary context, and passing it to the driver. Direct access to
    resource mapping cache is deprecated and will be removed in future cleanups.

    Methods:
        create(pool, listener_metadata, loadbalancer_metadata):
            Create a pool. Requires all necessary metadata/context to be passed.
        update(old_pool, pool_updates, listener_metadata, loadbalancer_metadata):
            Update a pool. Requires all necessary metadata/context to be passed.
        delete(pool, listener_metadata, loadbalancer_metadata):
            Delete a pool. Requires all necessary metadata/context to be passed.
        _update_listener_service_for_pool(pool, listener_metadata, loadbalancer_metadata):
            Internal helper to update LoxiLB service. Requires explicit metadata.
    """

    def __init__(self, api_client: Any, resource_mapper: Any, config: Any) -> None:
        """Initialize the PoolDriver.
        
        Args:
            api_client: LoxiLB API client instance
            resource_mapper: Resource mapper with ID mapping capabilities
            config: Driver configuration object
        """
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config

    def create(
        self,
        pool: Any,
        listener_metadata: dict[str, Any] | None = None,
        loadbalancer_metadata: dict[str, Any] | None = None,
    ) -> Any:
        """
        Create a pool.

        This method is stateless. All required context (listener/loadbalancer metadata)
        must be passed by the controller/worker. Direct cache access is deprecated.

        Args:
            pool: The pool object from Octavia
            listener_metadata: Metadata for the associated listener (dict, required if pool references a listener)
            loadbalancer_metadata: Metadata for the associated loadbalancer (dict, required if pool references a loadbalancer)

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the pool creation fails
            LoxiLBValidationException: If the pool configuration is invalid
        """
        # Use type_utils to handle both dictionary and object types
        pool_id = type_utils.get_id(pool, id_attr="id", fallback_attrs=["pool_id"])
        lb_algorithm = type_utils.get_attribute(pool, "lb_algorithm", "ROUND_ROBIN")

        # ARCH-02 (Plan 04-06): defense-in-depth guard mirroring
        # LoadBalancerDriver.create(). Surfaces a misconfiguration as a clear
        # LoxiLBConfigurationException instead of a downstream AttributeError.
        if self.resource_mapper is None:
            raise exceptions.LoxiLBConfigurationException(
                "resource_mapper is None — PoolDriver.create() requires a "
                "ResourceMappingStore instance. Ensure _build_store() is called "
                "in the task __init__ (ARCH-02).",
            )

        LOG.info("Creating pool %s with algorithm %s",
                pool_id, 
                lb_algorithm)

        # Debug log to print full pool attributes
        pool_attrs = _get_attr(pool, "__dict__", pool) if not isinstance(pool, dict) else pool
        LOG.debug("Pool input attributes:\n%s", pprint.pformat(pool_attrs))
        LOG.debug("Listener metadata: %s", pprint.pformat(listener_metadata))
        LOG.debug("Loadbalancer metadata: %s", pprint.pformat(loadbalancer_metadata))

        try:
            # Step 1: Validate pool configuration
            self._validate_pool_config(pool)

            # Step 2: Check if pool already exists to prevent conflicts
            existing_mapping = self.resource_mapper.get_by_octavia_id(pool_id)

            if existing_mapping:
                LOG.warning("Pool %s already has mapping %s, updating instead",
                           pool_id, existing_mapping)
                return self.update(pool, {})

            # Step 3: Generate pool identifier for mapping
            # Pools don't have direct LoxiLB equivalents, so we use the pool ID as the key
            pool_mapping_key = f"pool-{pool_id}"

            # Step 4: Extract pool attributes based on type
            # Debug log to print full pool attributes


            # Use type_utils to extract all pool attributes
            type_utils.get_attribute(pool, "name")
            type_utils.get_attribute(pool, "description")
            protocol = type_utils.get_attribute(pool, "protocol", "HTTP")
            type_utils.get_attribute(pool, "session_persistence")
            admin_state_up = type_utils.get_attribute(pool, "admin_state_up", True)
            listener_id = type_utils.get_attribute(pool, "listener_id")
            # Flexible extraction for listener_id
            if not listener_id and listener_metadata:
                listener_id = _get_attr(listener_metadata, "id")
            loadbalancer_id = type_utils.get_attribute(pool, "loadbalancer_id")
            # Flexible extraction for loadbalancer_id
            if not loadbalancer_id and loadbalancer_metadata:
                loadbalancer_id = _get_attr(loadbalancer_metadata, "id")
            type_utils.get_attribute(pool, "members", []) or []
                
            # Store pool configuration in metadata for later use
            # Encode traceability name (D-05/EXT-04 traceability): build service name from
            # loadbalancer context so the pool can be traced to its parent LB.
            project_id_for_name = ""
            lb_id_for_name = loadbalancer_id or ""
            if loadbalancer_metadata:
                project_id_for_name = _get_attr(
                    loadbalancer_metadata, "project_id", ""
                ) or ""
                lb_id_for_name = (
                    _get_attr(loadbalancer_metadata, "id", "") or lb_id_for_name
                )
            _make_service_name(
                project_id_for_name, lb_id_for_name, suffix="pool"
            )
            # ARCH-02/EXT-01: ResourceMappingStore replaces the legacy in-memory
            # mapping cache. service_name holds the pool mapping key
            # (f"pool-{pool_id}") preserving the get_by_octavia_id return
            # contract. Free-form metadata blobs are dropped — authoritative
            # pool attributes live in the Octavia DB.
            self.resource_mapper.insert_resource_mapping(
                octavia_id=pool_id,
                project_id=project_id_for_name,
                octavia_resource_type="pool",
                service_name=pool_mapping_key,
                original_protocol=protocol,
            )

            # Step 5: If pool is associated with an existing listener, update the LoxiLB service
            has_listener = bool(type_utils.get_attribute(pool, "listener_id"))
            listener_update_failed = False
            if has_listener and listener_metadata and loadbalancer_metadata:
                try:
                    self._update_listener_service_for_pool(pool, listener_metadata, loadbalancer_metadata)
                except Exception as e:
                    LOG.warning("Failed to update listener service for new pool %s: %s", pool_id, e)
                    listener_update_failed = True
                    
            # Ensure pool metadata is updated to reflect the pool is active, even if listener update failed
            self._update_pool_metadata(pool_id, {"status": lib_consts.ACTIVE})
            
            if listener_update_failed:
                LOG.info("Pool %s created successfully but listener service update failed. Pool is still marked as ACTIVE.", pool_id)

            LOG.info("Successfully created pool %s", pool_id)

            # Step 6: Return status information to Octavia
            # Get admin_state_up based on type
            admin_state_up = type_utils.get_attribute(pool, "admin_state_up", True)
                
            return {
                "status": {
                    "id": pool_id,
                    "provisioning_status": lib_consts.ACTIVE,
                    "operating_status": lib_consts.ONLINE if admin_state_up else lib_consts.OFFLINE
                }
            }

        except exceptions.LoxiLBValidationException:
            # Re-raise validation exceptions as-is
            raise
        except Exception as e:
            LOG.error("Failed to create pool %s: %s", pool_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="create_pool",
                resource_type="pool",
                resource_id=pool_id,
                reason=str(e),
            ) from e

    def update(
        self,
        old_pool: Any,
        pool_updates: dict[str, Any],
        listener_metadata: dict[str, Any] | None = None,
        loadbalancer_metadata: dict[str, Any] | None = None,
    ) -> Any:
        """
        Update a pool.

        This method is stateless. All required context (listener/loadbalancer metadata)
        must be passed by the controller/worker. Direct cache access is deprecated.

        Args:
            old_pool: The pool object or dictionary before the update
            pool_updates: Dictionary with the changed attributes
            listener_metadata: Metadata for the associated listener (dict, required if pool references a listener)
            loadbalancer_metadata: Metadata for the associated loadbalancer (dict, required if pool references a loadbalancer)

        Returns:
            dict: Status information for Octavia

        Raises:
            LoxiLBOperationException: If the pool update fails
        """
        # Use type_utils to handle both dictionary and object types
        pool_id = type_utils.get_id(old_pool, id_attr="id", fallback_attrs=["pool_id"])
            
        LOG.info("Updating pool %s with changes: %s", pool_id, pool_updates.keys())

        try:
            # ARCH-02/EXT-01: store-backed existence check (the store carries
            # no metadata blob — authoritative pool attributes live in the
            # Octavia DB; listener association comes from the pool object /
            # passed metadata, not from a stored blob).
            current_sn = self.resource_mapper.get_by_octavia_id(pool_id)
            if not current_sn:
                LOG.warning("No ID mapping found for pool %s during update", pool_id)
                # Create the pool if it doesn't exist
                # Merge old_pool with updates for creation
                if isinstance(old_pool, dict):
                    new_pool = {**old_pool, **pool_updates}
                else:
                    # Convert object to dict and apply updates using extract_attr
                    new_pool = {}
                    for attr in dir(old_pool):
                        if not attr.startswith('_') and not callable(_get_attr(old_pool, attr)):
                            new_pool[attr] = _get_attr(old_pool, attr)
                    new_pool.update(pool_updates)
                return self.create(new_pool, listener_metadata, loadbalancer_metadata)

            # Listener association is derived from the pool object or the
            # explicitly-passed listener_metadata (controller/worker owns state).
            #
            # Bug #45: the full pool-UPDATE flow (controller_worker.update_pool)
            # passes a server-side Octavia ``Pool`` data_model OBJECT as
            # ``old_pool`` (attribute access, not a mapping). A bare
            # ``{**old_pool, **pool_updates}`` raised
            # ``TypeError: 'Pool' object is not a mapping`` (re-wrapped as the
            # LoxiLBAPIException seen at loxilb_tasks.py:439), breaking every
            # PoolScenarioTest CRUD. Normalize to a dict first — type_utils.to_dict
            # handles dict passthrough, octavia data_model ``.to_dict()``, and
            # attribute-only fallback. Mirrors the object-safe create() path.
            updated_pool = {**type_utils.to_dict(old_pool), **pool_updates}
            has_listener = bool(type_utils.get_attribute(updated_pool, "listener_id"))

            # Step 3: Handle admin state changes
            if "admin_state_up" in pool_updates:
                admin_state = pool_updates["admin_state_up"]
                if not admin_state:
                    LOG.info("Disabling pool %s", pool_id)
                    # Idempotent re-mark of the mapping (M1)
                    self._update_pool_metadata(pool_id, {"admin_state_up": False})

                    # Update any associated listener services
                    if has_listener and listener_metadata and loadbalancer_metadata:
                        try:
                            self._update_listener_service_for_pool(updated_pool, listener_metadata, loadbalancer_metadata)
                        except Exception as e:
                            LOG.warning("Failed to update listener for disabled pool %s: %s", pool_id, e)

                    return {
                        "status": {
                            "id": pool_id,
                            "provisioning_status": lib_consts.ACTIVE,
                            "operating_status": lib_consts.OFFLINE
                        }
                    }

            # Step 4: Persist mapping (idempotent; store carries no config blob)
            self._update_pool_metadata(pool_id, {})

            # Step 5: Update any associated LoxiLB services
            if has_listener and listener_metadata and loadbalancer_metadata:
                try:
                    self._update_listener_service_for_pool(updated_pool, listener_metadata, loadbalancer_metadata)
                    LOG.info("Updated LoxiLB service for pool %s changes", pool_id)
                except Exception as e:
                    LOG.warning("Failed to update listener service for pool %s: %s", pool_id, e)

            LOG.info("Successfully updated pool %s", pool_id)

            # Step 6: Return status information to Octavia
            # Get admin_state_up based on type
            admin_state_up = type_utils.get_attribute(updated_pool, "admin_state_up", True)
                
            return {
                "status": {
                    "id": pool_id,
                    "provisioning_status": lib_consts.ACTIVE,
                    "operating_status": lib_consts.ONLINE if admin_state_up else lib_consts.OFFLINE
                }
            }

        except Exception as e:
            LOG.error("Failed to update pool %s: %s", pool_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="update_pool",
                resource_type="pool",
                resource_id=pool_id,
                reason=str(e),
            ) from e

    def delete(
        self,
        pool: Any,
        listener_metadata: dict[str, Any] | None = None,
        loadbalancer_metadata: dict[str, Any] | None = None,
    ) -> Any:
        """
        Delete a pool.

        This method is stateless. All required context (listener/loadbalancer metadata)
        must be passed by the controller/worker. Direct cache access is deprecated.

        Args:
            pool: The pool object or dictionary from Octavia
            listener_metadata: Metadata for the associated listener (dict, required if pool references a listener)
            loadbalancer_metadata: Metadata for the associated loadbalancer (dict, required if pool references a loadbalancer)

        Returns:
            dict: Status information for Octavia
        """
        # Use type_utils to handle both dictionary and object types
        pool_id = type_utils.get_id(pool, id_attr="id", fallback_attrs=["pool_id"])
            
        LOG.info("Deleting pool %s", pool_id)

        try:
            # ARCH-02/EXT-01: store-backed existence check.
            pool_sn = self.resource_mapper.get_by_octavia_id(pool_id)
            # CR-05: The listener's default_pool_id must NOT be cleared here via
            # direct octavia.db access — this sub-driver runs inside octavia-api
            # (no DB access per RUNTIME-07) or inside a TaskFlow task where the
            # repository is already accessible via LoxiLBControllerWorker.
            # Listener association is derived from the pool object / passed
            # metadata, not a stored blob. Log the association if present.
            listener_id = type_utils.get_attribute(pool, "listener_id")
            if listener_id:
                LOG.info(
                    "Pool %s is associated with listener %s; "
                    "controller-worker must clear default_pool_id via repository",
                    pool_id,
                    listener_id,
                )
            if not pool_sn:
                LOG.info("No mapping found for pool %s, it may already be deleted", pool_id)
                return {
                    "status": {
                        "id": pool_id,
                        "provisioning_status": lib_consts.DELETED,
                        "operating_status": lib_consts.OFFLINE
                    }
                }
            if listener_id and listener_metadata and loadbalancer_metadata:
                try:
                    # Bug #45 (same latent pattern as update() L265): the full
                    # pool-DELETE flow passes a server-side Octavia ``Pool``
                    # data_model OBJECT (attribute access, not a mapping). A bare
                    # ``{**pool, "members": []}`` raises
                    # ``TypeError: 'Pool' object is not a mapping``. Normalize to
                    # a dict first via type_utils.to_dict (dict passthrough +
                    # data_model ``.to_dict()`` + attribute-only fallback).
                    empty_pool = {**type_utils.to_dict(pool), "members": []}
                    self._update_listener_service_for_pool(empty_pool, listener_metadata, loadbalancer_metadata)
                    LOG.info("Cleared pool %s endpoints from LoxiLB service", pool_id)
                except Exception as e:
                    LOG.warning("Failed to clear pool %s from LoxiLB service: %s", pool_id, e)
            self.resource_mapper.delete_resource_mapping(pool_id)
            LOG.info("Successfully deleted pool %s", pool_id)
            return {
                "status": {
                    "id": pool_id,
                    "provisioning_status": lib_consts.DELETED,
                    "operating_status": lib_consts.OFFLINE
                }
            }
        except Exception as e:
            LOG.error("Failed to delete pool %s: %s", pool_id, e)
            self.resource_mapper.delete_resource_mapping(pool_id)
            return {
                "status": {
                    "id": pool_id,
                    "provisioning_status": lib_consts.ERROR,
                    "operating_status": lib_consts.OFFLINE
                }
            }

    def get(self, pool_id: str) -> Any:
        """Get pool information.

        Retrieves pool information from stored metadata since pools are not
        standalone resources in LoxiLB.

        Args:
            pool_id: UUID of the pool

        Returns:
            dict: Pool information in Octavia format

        Raises:
            LoxiLBResourceNotFoundException: If pool is not found
        """
        LOG.debug("Getting pool %s", pool_id)

        try:
            # Step 1: Get pool mapping (ARCH-02/EXT-01: store-backed).
            pool_sn = self.resource_mapper.get_by_octavia_id(pool_id)

            if not pool_sn:
                raise exceptions.LoxiLBResourceNotFoundException(
                    resource_type="pool",
                    resource_id=pool_id,
                    endpoint="metadata_storage"
                )

            # Step 2: Build the Octavia pool view. The store carries no
            # free-form metadata blob; authoritative pool attributes live in
            # the Octavia DB. We surface mapping existence + sane defaults.
            pool_data = {
                "id": pool_id,
                "name": f"pool-{pool_id[:8]}",
                "description": "",
                "lb_algorithm": "ROUND_ROBIN",
                "protocol": "HTTP",
                "session_persistence": None,
                "admin_state_up": True,
                "operating_status": lib_consts.ONLINE,
                "provisioning_status": lib_consts.ACTIVE,
                "created_at": None,
                "updated_at": None,
                "project_id": None,  # Not available - would need OpenStack context
                "listener_id": None,
                "loadbalancer_id": None,
                "members": [],
                "health_monitor_id": None,
            }

            return pool_data

        except Exception as e:
            LOG.error("Failed to get pool %s: %s", pool_id, e)
            raise

    def get_all(self) -> Any:
        """Get all pools managed by this driver.

        Returns:
            list: List of pool dictionaries in Octavia format
        """
        LOG.debug("Getting all pools")

        # L1 NOTE (ARCH-02/EXT-01): list_all_lb_mappings() filters to
        # type='loadbalancer' only and returns silently empty for pools. Pools
        # are not enumerated independently from the store; the Octavia DB is
        # authoritative for listing. Return an empty list.
        LOG.debug(
            "loxilb:pool get_all via store not yet implemented; "
            "returning empty list (Octavia DB is authoritative)"
        )
        return []

    # Helper methods

    def _extract_session_persistence(self, pool: Any) -> Any:
        """Extract session persistence configuration from pool.
        
        Args:
            pool: Pool object or dictionary
            
        Returns:
            dict: Session persistence configuration or None
        """
        return type_utils.get_attribute(pool, "session_persistence")

    def _validate_pool_config(self, pool: Any) -> None:
        """Validate pool configuration.
        
        Args:
            pool: Pool object or dictionary to validate
            
        Raises:
            LoxiLBValidationException: If validation fails
        """
        errors = []

        # Use type_utils to handle both dictionary and object types
        pool_id = type_utils.get_id(pool, id_attr="id", fallback_attrs=["pool_id"])
        protocol = type_utils.get_attribute(pool, "protocol")
        protocol_str = type_utils.get_attribute(pool, "protocol", "").upper() if protocol else ""
        lb_algorithm = type_utils.get_attribute(pool, "lb_algorithm", "ROUND_ROBIN")
            
        # Debug log to help diagnose ID issues
        LOG.debug("Validating pool with ID: %s", pool_id)
            
        # Required fields validation
        if not pool_id:
            # If we're in create mode, the pool ID should be provided by Octavia
            # Log more details about the pool object to help diagnose
            if not isinstance(pool, dict):
                LOG.error("Pool object missing ID. Pool attributes: %s", 
                          ", ".join([attr for attr in dir(pool) 
                                    if not attr.startswith('_') and not callable(getattr(pool, attr))]))
            errors.append("Pool ID is required")

        if not protocol:
            errors.append("Pool protocol is required")

        # Validate protocol
        supported_protocols = ["HTTP", "HTTPS", "TCP", "UDP", "SCTP"]
        if protocol_str not in supported_protocols:
            errors.append(f"Unsupported pool protocol: {protocol_str}")

        # Validate load balancing algorithm
        # Octavia standard algorithms
        octavia_algorithms = ["ROUND_ROBIN", "LEAST_CONNECTIONS", "SOURCE_IP", "SOURCE_IP_PORT"]
        # LoxiLB extended algorithms (for advanced use cases)
        loxilb_extended_algorithms = ["PRIORITY"]
        supported_algorithms = octavia_algorithms + loxilb_extended_algorithms
        
        if lb_algorithm not in supported_algorithms:
            errors.append(f"Unsupported load balancing algorithm: {lb_algorithm}. "
                         f"Supported: {', '.join(supported_algorithms)}")

        # Validate session persistence if provided
        session_persistence = _get_attr(pool, "session_persistence")
            
        if session_persistence:
            # Handle both dict and object types for session_persistence
            persistence_type = _get_attr(session_persistence, "type")
                
            if persistence_type not in ["SOURCE_IP", "HTTP_COOKIE", "APP_COOKIE"]:
                errors.append(f"Unsupported session persistence type: {persistence_type}")

        if errors:
            raise exceptions.LoxiLBValidationException(
                resource_type="pool",
                validation_errors=errors
            )

    def _update_pool_metadata(self, pool_id: str, updates: dict[str, Any]) -> None:
        """Persist the pool mapping idempotently (ARCH-02/EXT-01).

        The ResourceMappingStore carries no free-form metadata blob, so the
        ``updates`` dict (config fields, admin_state) is intentionally NOT
        persisted here — those attributes are authoritative in the Octavia DB.
        This helper only guarantees the mapping row exists, using a
        delete+re-insert idempotent pattern guarded by IntegrityError (M1):
        if the row already exists with the same key, the re-insert is a no-op.

        Args:
            pool_id: Pool UUID
            updates: Dictionary of updates (ignored — DB is authoritative)
        """
        existing_sn = self.resource_mapper.get_by_octavia_id(pool_id)
        if not existing_sn:
            # Nothing to keep alive; the create() path owns first insert.
            return
        # Idempotent re-mark: re-insert preserves the existing service_name.
        # Mapping already exists — idempotent (M1 / threat T-04-08-02).
        with contextlib.suppress(IntegrityError):
            self.resource_mapper.insert_resource_mapping(
                octavia_id=pool_id,
                project_id="",
                octavia_resource_type="pool",
                service_name=existing_sn,
            )

    def _update_listener_service_for_pool(
        self,
        pool: Any,
        listener_metadata: dict[str, Any] | None = None,
        loadbalancer_metadata: dict[str, Any] | None = None,
    ) -> None:
        """
        Update the LoxiLB service when pool configuration changes.

        This method is stateless. All required context (listener/loadbalancer metadata)
        must be passed by the controller/worker. Direct cache access is deprecated.

        Args:
            pool: Pool object or dictionary with current configuration
            listener_metadata: Metadata for the associated listener (dict, required)
            loadbalancer_metadata: Metadata for the associated loadbalancer (dict, required)
        """
        pool_id = type_utils.get_id(pool, id_attr="id", fallback_attrs=["pool_id"])
        listener_id = type_utils.get_attribute(pool, "listener_id")
        
        if not listener_id:
            LOG.debug("Pool %s has no associated listener, skipping service update", pool_id)
            return
        if not listener_metadata or not loadbalancer_metadata:
            LOG.warning("Listener/loadbalancer metadata required for pool %s update", pool_id)
            return
        try:
            loadbalancer = {
                "id": _get_attr(loadbalancer_metadata, "id"),
                "vip": {"ip_address": _get_attr(loadbalancer_metadata, "vip_ip")}
            }
            pool_dict = pool if isinstance(pool, dict) else {attr: getattr(pool, attr) for attr in dir(pool) if not attr.startswith('_') and not callable(getattr(pool, attr))}
            listener = {
                "id": listener_id,
                "protocol": _get_attr(listener_metadata, "protocol", "HTTP").upper(),
                "protocol_port": _get_attr(listener_metadata, "port"),
                "default_pool": pool_dict
            }
            # #36 cross-subnet: resolve effective vip_mode (per-LB flavor on
            # loadbalancer_metadata overrides global CONF.loxilb.vip_mode, D-01)
            # + operator nat_mode so the translator forces onearm for l2_aap.
            # Guard on isinstance(dict): in the controller-worker path
            # loadbalancer.flavor is an octavia Flavor ORM object, and
            # `"vip_mode" in <Flavor>` raises "argument of type 'Flavor' is not
            # iterable". Only a flavor-metadata dict carries vip_mode.
            _flavor = _get_attr(loadbalancer_metadata, "flavor", None)
            if isinstance(_flavor, dict) and "vip_mode" in _flavor:
                _vip_mode = _flavor["vip_mode"]
            else:
                _vip_mode = getattr(self.config, "vip_mode", "l2_aap")
            loxilb_config = lb_to_loxilb_service_from_dict(
                loadbalancer,
                listener,
                nat_mode=getattr(self.config, "nat_mode", None),
                vip_mode=_vip_mode,
            )
            self.api_client.create_loadbalancer(loxilb_config)
            LOG.info("Successfully updated LoxiLB service for pool %s changes", pool_id)
        except Exception as e:
            LOG.error("Failed to update LoxiLB service for pool %s: %s", pool_id, e)
            raise exceptions.LoxiLBOperationException(
                operation="update_listener_for_pool",
                resource_type="pool",
                resource_id=pool_id,
                reason=str(e)
            ) from e

    # TODO: Refactor create, update, delete to remove all cache access and require controller/worker to pass all needed metadata
