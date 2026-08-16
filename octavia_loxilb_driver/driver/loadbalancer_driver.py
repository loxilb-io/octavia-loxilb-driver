# octavia_loxilb_driver/driver/loadbalancer_driver.py
import contextlib
from typing import Any

from octavia_lib.api.drivers import exceptions as driver_exceptions
from octavia_lib.common import constants as lib_consts  # noqa: F401
from oslo_log import log as logging
from sqlalchemy.exc import IntegrityError

from octavia_loxilb_driver.common import exceptions, utils
from octavia_loxilb_driver.common.utils import _make_service_name
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service_from_dict,
)

LOG = logging.getLogger(__name__)


def _resolve_vip_mode(config: Any, flavor_metadata: dict[str, Any] | None) -> Any:
    """Resolve effective vip_mode for a load balancer.

    Args:
        config: oslo.config loxilb namespace (has .vip_mode attribute).
        flavor_metadata: Optional per-LB flavor dict.  If it contains a
            'vip_mode' key that key overrides the global config (D-01).

    Returns:
        str: 'bgp' or 'l2_aap'
    """
    if flavor_metadata and "vip_mode" in flavor_metadata:
        return flavor_metadata["vip_mode"]
    return getattr(config, "vip_mode", "l2_aap")


def _resolve_nat_mode(config: Any) -> str | None:
    """Resolve the operator-configured [loxilb] nat_mode (or None)."""
    return getattr(config, "nat_mode", None)

# General-purpose attribute extraction function
def _get_attr(obj: Any, key: str, default: Any = None) -> Any:
    """Safely extract attribute from dict or object."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)

def get_listener_id(listener: Any) -> Any:
    """Extract ID from listener object or dict.
    
    Args:
        listener: Listener object or dict
        
    Returns:
        str: Listener ID
    """
    listener_id = _get_attr(listener, "id")
    if not listener_id:
        listener_id = _get_attr(listener, "listener_id")
    return listener_id


class LoadBalancerDriver:
    """Load Balancer Management Driver for LoxiLB."""
    
    @staticmethod
    def get_vip_address(loadbalancer: Any) -> Any:
        """Extract VIP address from loadbalancer object or dict.
        
        Args:
            loadbalancer: Loadbalancer object or dict
            
        Returns:
            str: VIP address or None if not found
        """
        vip = None
        
        if isinstance(loadbalancer, dict):
            vip = _get_attr(loadbalancer.get("vip", {}), "ip_address")
            if not vip:
                vip = _get_attr(loadbalancer, "vip_address")
        else:
            vip = _get_attr(_get_attr(loadbalancer, "vip"), "ip_address")
            if not vip:
                vip = _get_attr(loadbalancer, "vip_address")
                
        return vip

    def __init__(self, api_client: Any, resource_mapper: Any, config: Any) -> None:
        self.api_client = api_client
        self.resource_mapper = resource_mapper
        self.config = config

    @staticmethod
    def _lb_listener_mapping_key(lb_id: str, listener_id: str | None) -> str:
        """Composite resource-mapping PK for one (lb, listener) service (CR-03).

        The ResourceMappingStore PK is ``octavia_id`` and one Octavia LB owns N
        listeners, each becoming a distinct LoxiLB service (distinct VIP:port).
        Keying every listener under the bare ``lb_id`` collided after the first
        insert (duplicate PK), losing N-1 services. A composite
        ``"{lb_id}:{listener_id}"`` key gives each listener-derived service its
        own row while staying distinct from the listener-tier row that
        ``ListenerDriver.create`` persists under the bare ``listener_id`` PK.

        Falls back to the bare ``lb_id`` when no listener id is available
        (single-service legacy shape), preserving backward-compatible lookups.
        """
        if listener_id:
            return f"{lb_id}:{listener_id}"
        return lb_id

    def _consume_native_id(
        self, lb_id: str, loxilb_service_key: Any, mapping_key: str
    ) -> None:
        """D-07: additive, capability-gated native-id / status consumption.

        Native opaque id (GAP-LX-001) and per-resource status (GAP-LX-004) are
        post-v6.0 LoxiLB primitives. They are consumed ONLY when the active
        version's adapter advertises them (``supports_gap`` — fail-closed off).
        ResourceMapper remains the SOLE id authority: a native id is additive /
        observability-only and NEVER overrides the octavia<->key mapping
        (Security T-08-06, spoofing).

        Dispositions:
          - capability OFF (v6.0): complete no-op — no GET-for-native-id, no
            store write, no stored-state change, no migration.
          - capability ON + a native-id persistence field present on the mapping
            store (``set_native_id``): read the native id from the LoxiLB GET
            response and store it additively (idempotent), leaving the
            octavia<->key authority untouched.
          - capability ON + NO native-id persistence field (the v6.0 schema this
            phase): read the native id, emit exactly one
            ``loxilb:native-id ... not persisted`` log line, and continue — do
            NOT raise and do NOT add a schema migration (persistence lands with
            the capability-on schema version, per D-07).
        """
        adapter = getattr(self.api_client, "version_adapter", None)
        supports_gap = getattr(adapter, "supports_gap", None)
        if not callable(supports_gap):
            return  # fail-closed: no adapter -> no native-id consumption
        if not supports_gap("GAP-LX-001"):
            return  # v6.0 / capability OFF -> complete no-op (D-07)

        # Capability ON: read the native id (observability / additive only).
        try:
            service = self.api_client.get_loadbalancer(
                loxilb_service_key, lb_id=lb_id
            )
        except Exception as e:
            LOG.warning(
                "loxilb:native-id read failed for %s (continuing on "
                "ResourceMapper alone): %s",
                loxilb_service_key, e
            )
            return

        service_args = (
            service.get("serviceArguments", {})
            if isinstance(service, dict)
            else {}
        )
        native_id = service_args.get("oid") or service_args.get("opaque")
        if not native_id:
            return  # nothing advertised on this response

        # Per-resource status (GAP-LX-004) is read-path only (drift/observability).
        if supports_gap("GAP-LX-004"):
            status = service_args.get("status")
            if status is not None:
                LOG.debug(
                    "loxilb:native-status %s for service %s (observability only)",
                    status, loxilb_service_key
                )

        set_native_id = getattr(self.resource_mapper, "set_native_id", None)
        if callable(set_native_id):
            # Additive store — never replaces the octavia<->key mapping.
            try:
                set_native_id(mapping_key, native_id)
            except Exception as e:
                LOG.warning(
                    "loxilb:native-id additive store failed for %s "
                    "(ResourceMapper stays authoritative): %s",
                    mapping_key, e
                )
            return

        # No persistence field this phase -> logs-and-continues (path-1 contract).
        LOG.info(
            "loxilb:native-id %s for service %s (not persisted; no native-id "
            "field this phase)",
            native_id, loxilb_service_key
        )

    def create(self, loadbalancer: Any) -> None:
        """Create a load balancer.

        This method is called when a load balancer is created. In LoxiLB,
        a load balancer is defined by a service rule (VIP:port) which is
        equivalent to an Octavia listener. Therefore, we iterate through the
        listeners associated with the load balancer and create a LoxiLB
        service for each.

        :param loadbalancer: The load balancer object from Octavia.
        """
        # Handle both dictionary and object types for loadbalancer
        lb_id = None
        listeners = []
        
        if isinstance(loadbalancer, dict):
            lb_id = _get_attr(loadbalancer, "loadbalancer_id")
            listeners = _get_attr(loadbalancer, "listeners", [])
        else:
            lb_id = _get_attr(loadbalancer, "loadbalancer_id", str(loadbalancer))
            listeners = _get_attr(loadbalancer, "listeners", [])
            
        LOG.info("loxilb:Creating load balancer %s", lb_id)

        # CR-04: guard against None resource_mapper (Phase 3 call path via
        # CreateLoadBalancerInLoxiLB task passes resource_mapper=None).
        if self.resource_mapper is None:
            raise exceptions.LoxiLBConfigurationException(
                "resource_mapper is None — LoadBalancerDriver.create() requires a "
                "ResourceMapper instance. Ensure the controller-worker strategy "
                "injects a ResourceMappingStore before calling this task (Phase 4).",
            )

        if not listeners:
            LOG.info(
                "loxilb:Load balancer %s has no listeners, nothing to create in LoxiLB.",
                lb_id,
            )
            # Update status to ACTIVE even if there are no listeners
            # Always log the status update attempt
            LOG.info(
                "loxilb:Load balancer %s has no listeners, nothing to create in LoxiLB.",
                lb_id,
            )
            
            # Status updates are now handled by the controller worker via RPC
            LOG.info(
                "loxilb:Status updates for load balancer %s are handled by the controller worker",
                lb_id,
            )
            return

        for listener in listeners:
            loxilb_service_key = None
            try:
                LOG.debug(
                    "loxilb:Processing listener %s for load balancer %s",
                    get_listener_id(listener),
                    lb_id,
                )
                
                # Step 0: Resolve effective vip_mode (per-LB flavor overrides
                # global CONF.loxilb.vip_mode, D-01) + operator nat_mode. #36
                # cross-subnet: vip_mode=l2_aap forces onearm in the translator.
                flavor_metadata = _get_attr(loadbalancer, "flavor", None) or {}
                vip_mode = _resolve_vip_mode(self.config, flavor_metadata)
                nat_mode = _resolve_nat_mode(self.config)

                # Step 1: Map Octavia resources to LoxiLB format (M3 fix:
                # dict-native translator replaces the old mapper forward call).
                lb_data = lb_to_loxilb_service_from_dict(
                    loadbalancer, listener, nat_mode=nat_mode, vip_mode=vip_mode
                )

                # Step 2: Extract LoxiLB service identifier
                service_args = lb_data["serviceArguments"]
                external_ip = service_args["externalIP"]
                port = service_args["port"]
                protocol = service_args["protocol"]

                # NOTE: serviceArguments["bgp"] is now single-sourced in the
                # translator lb_to_loxilb_service_from_dict (VIP-01/D-01/D-04),
                # which set it above from the same vip_mode passed at line 265 —
                # no divergent double-set here. Cross-tenant VIP isolation
                # belongs in ExternalClusterStrategy.bootstrap() per RESEARCH.md.

                # Step 2b: Encode traceability name (D-05)
                project_id = _get_attr(loadbalancer, "project_id", "") or ""
                service_args["name"] = _make_service_name(project_id, lb_id)
                
                loxilb_service_key = utils.get_loxilb_service_key(
                    external_ip, port, protocol
                )
                
                # Step 3: Check if service already exists (idempotency)
                existing_service = None
                try:
                    # Pass lb_id to use management network IP for API communication
                    existing_service = self.api_client.get_loadbalancer(loxilb_service_key, lb_id=lb_id)
                    if existing_service:
                        LOG.info(
                            "LoxiLB service %s already exists, updating instead of creating",
                            loxilb_service_key
                        )
                        # Pass lb_id to use management network IP for API communication
                        self.api_client.update_loadbalancer(loxilb_service_key, lb_data)
                    else:
                        # Step 4: Create new service in LoxiLB
                        # lb_id is extracted from the name in create_loadbalancer method
                        self.api_client.create_loadbalancer(lb_data)
                        
                except exceptions.LoxiLBResourceNotFoundException:
                    # Service doesn't exist, create it
                    # lb_id is extracted from the name in create_loadbalancer method
                    self.api_client.create_loadbalancer(lb_data)
                
                # Step 5: Persist the ID mapping for future operations (B3 fix:
                # ResourceMappingStore replaces the old in-memory mapping dict).
                #
                # CR-03: the mapping PK is octavia_id. Keying every listener's
                # LoxiLB service under the bare lb_id collided after the first
                # listener (duplicate-PK IntegrityError swallowed as a no-op),
                # so only the first listener's service_key was recoverable and
                # the other N-1 services leaked on delete. Key each per-listener
                # service on a composite (lb_id, listener_id) PK so all N rows
                # persist distinctly. delete() reconstructs the same composite
                # keys from the loadbalancer's listeners (with a legacy bare
                # lb_id fallback).
                mapping_key = self._lb_listener_mapping_key(
                    lb_id, get_listener_id(listener)
                )
                try:
                    self.resource_mapper.insert_resource_mapping(
                        octavia_id=mapping_key,
                        project_id=project_id,
                        octavia_resource_type="loadbalancer",
                        service_name=loxilb_service_key,
                        vip=external_ip,
                        port=port,
                        original_protocol=protocol,
                        loxilb_collapsed_protocol=(
                            utils.map_octavia_protocol_to_loxilb(protocol)
                        ),
                    )
                except IntegrityError:
                    LOG.debug(
                        "loxilb:Resource mapping for %s already exists, "
                        "treating insert as idempotent no-op",
                        mapping_key,
                    )

                # D-07 (08-03): additive, capability-gated native-id consumption.
                # ResourceMapper stays authoritative; this never overrides the
                # octavia<->key mapping just persisted above.
                self._consume_native_id(lb_id, loxilb_service_key, mapping_key)

                LOG.info(
                    "loxilb:loxilb:Successfully created LoxiLB service %s for listener %s (LB %s)",
                    loxilb_service_key, get_listener_id(listener), lb_id
                )

            except exceptions.LoxiLBMappingException as e:
                LOG.error(
                    "loxilb:Failed to map listener %s to LoxiLB format: %s",
                    get_listener_id(listener),
                    e,
                )
                # Clean up any partial mapping on failure (CR-03: composite key)
                if loxilb_service_key:
                    # Best effort cleanup
                    with contextlib.suppress(Exception):
                        self.resource_mapper.delete_resource_mapping(
                            self._lb_listener_mapping_key(
                                lb_id, get_listener_id(listener)
                            )
                        )

                raise driver_exceptions.DriverError(
                    user_fault_string=f"Failed to process listener {listener.get('id')}: {e.fault_string}",
                    operator_fault_string=str(e),
                ) from e
            except Exception as e:
                LOG.error(
                    "An unexpected error occurred while creating rule for listener %s: %s",
                    get_listener_id(listener),
                    e,
                )
                # Clean up any partial mapping on failure (CR-03: composite key)
                if loxilb_service_key:
                    try:
                        self.resource_mapper.delete_resource_mapping(
                            self._lb_listener_mapping_key(
                                lb_id, get_listener_id(listener)
                            )
                        )
                        # Also try to clean up the LoxiLB service if it was created
                        # Pass lb_id to use management network IP for API communication
                        self.api_client.delete_loadbalancer(loxilb_service_key, lb_id=lb_id)
                    except Exception:
                        pass  # nosec B110  best-effort; failure is non-fatal
                        
                # This will mark the LB as ERROR
                raise driver_exceptions.DriverError(
                    user_fault_string=f"Failed to create load balancer {lb_id}",
                    operator_fault_string=str(e),
                ) from e

        LOG.info("loxilb:Load balancer %s created successfully", lb_id)
        
        # Note: Status updates are now handled by the controller worker via RPC
        LOG.info("loxilb:Status updates for load balancer %s are handled by the controller worker", lb_id)

    def _admin_state_candidate_keys(
        self, loadbalancer: Any, lb_id: str
    ) -> list[str]:
        """Per-listener composite keys + bare lb_id (mirror update/delete)."""
        listeners = _get_attr(loadbalancer, "listeners", []) or []
        keys = [
            self._lb_listener_mapping_key(lb_id, get_listener_id(listener))
            for listener in listeners
        ]
        keys.append(lb_id)  # legacy single-service fallback
        return keys

    def _toggle_admin_state(
        self, loadbalancer: Any, lb_id: str, is_up: bool
    ) -> dict[str, Any]:
        """D-06: in-place admin_state toggle (DELETE-rule / re-POST upsert).

        Preserves the Octavia LB row + VIP unconditionally — never tears down or
        deallocates the octavia-owned VIP (bug #48 / Pitfall 5). v6.0 has no
        PATCH verb (path 2), so:

          - disable (is_up=False): ``api_client.delete_loadbalancer_rule`` removes
            only the LoxiLB child rule; a rule-delete error is logged, NOT raised
            (a hard failure here would orphan the octavia VIP). Returns OFFLINE.
          - enable (is_up=True): re-POST the composite via
            ``lb_to_loxilb_service_from_dict`` + ``api_client.create_loadbalancer``
            (idempotent upsert keyed VIP:port:proto). Returns ONLINE.

        Returns a status dict with ``operating_status`` ONLINE/OFFLINE.
        """
        listeners = _get_attr(loadbalancer, "listeners", []) or []
        candidate_keys = self._admin_state_candidate_keys(loadbalancer, lb_id)

        if is_up:
            LOG.info(
                "loxilb:Enabling load balancer %s in place (re-POST upsert)", lb_id
            )
            _flavor = _get_attr(loadbalancer, "flavor", None) or {}
            for listener in listeners:
                try:
                    recreated_config = lb_to_loxilb_service_from_dict(
                        loadbalancer,
                        listener,
                        nat_mode=_resolve_nat_mode(self.config),
                        vip_mode=_resolve_vip_mode(self.config, _flavor),
                    )
                    self.api_client.create_loadbalancer(recreated_config)
                except Exception as e:
                    LOG.error(
                        "loxilb:Failed to re-enable load balancer %s "
                        "(listener %s): %s",
                        lb_id, get_listener_id(listener), e
                    )
                    raise driver_exceptions.DriverError(
                        user_fault_string=(
                            f"Failed to enable load balancer {lb_id}"
                        ),
                        operator_fault_string=str(e),
                    ) from e
            return {
                "id": lb_id,
                "provisioning_status": "ACTIVE",
                "operating_status": "ONLINE",
            }

        # disable: remove ONLY the loxilb child rule for each mapped service.
        LOG.info(
            "loxilb:Disabling load balancer %s in place (delete child rule, "
            "preserve VIP+row)", lb_id
        )
        for mapping_key in candidate_keys:
            loxilb_service_key = self.resource_mapper.get_by_octavia_id(mapping_key)
            if not loxilb_service_key:
                continue
            try:
                # CR-02: use the rsplit-based parse helper (handles IPv6 and a
                # missing "/" separator) rather than a bare split() that raises
                # ValueError on a malformed/legacy key.
                parsed = utils.parse_loxilb_service_key(loxilb_service_key)
                self.api_client.delete_loadbalancer_rule(
                    parsed["external_ip"],
                    parsed["port"],
                    parsed["protocol"],
                    lb_id=lb_id,
                )
            except Exception as e:
                # Pitfall 5: never let a rule-delete failure orphan the octavia
                # VIP. Log and continue — the LB row + VIP stay intact.
                LOG.warning(
                    "loxilb:admin_state disable: failed to delete child rule "
                    "%s for load balancer %s (VIP/row preserved): %s",
                    loxilb_service_key, lb_id, e
                )
        return {
            "id": lb_id,
            "provisioning_status": "ACTIVE",
            "operating_status": "OFFLINE",
        }

    def update(
        self, loadbalancer: Any, loadbalancer_updates: dict[str, Any]
    ) -> Any:
        """Update a load balancer.

        Handles updates to the load balancer. This method demonstrates how
        ID mapping enables finding and updating existing LoxiLB services
        when only the Octavia load balancer ID is provided.

        :param loadbalancer: The load balancer object before the update.
        :param loadbalancer_updates: A dict with the changed attributes.
        """
        # Handle both dictionary and object types for loadbalancer
        lb_id = None
        
        lb_id = _get_attr(loadbalancer, "loadbalancer_id", str(loadbalancer))
            
        LOG.info("loxilb:Updating load balancer %s", lb_id)

        # WR-NEW-01: mirror create()/delete() composite-key handling. CR-03
        # changed create()/delete() to key each per-listener LoxiLB service on
        # a composite "{lb_id}:{listener_id}" PK via _lb_listener_mapping_key.
        # update() previously looked up the BARE lb_id, which always missed for
        # multi-listener LBs created post-CR-03 — degrading to a list-scan
        # recovery, touching only one service, and writing a duplicate bare-id
        # breadcrumb row that orphaned the composite rows on stale cleanup.
        # Build the same candidate-key set delete() uses (per-listener composite
        # keys + bare lb_id legacy fallback) and operate on each independently.
        listeners = _get_attr(loadbalancer, "listeners", []) or []
        candidate_keys = [
            self._lb_listener_mapping_key(lb_id, get_listener_id(listener))
            for listener in listeners
        ]
        # Legacy single-key shape (pre-CR-03 rows persisted under bare lb_id).
        candidate_keys.append(lb_id)

        # Step 1: Use ID mapping to find existing LoxiLB service(s) (B3 fix:
        # store.get_by_octavia_id replaces the old mapping-dict lookup).
        any_mapping_found = any(
            self.resource_mapper.get_by_octavia_id(key) for key in candidate_keys
        )

        if not any_mapping_found:
            LOG.warning(
                "No ID mapping found for load balancer %s during update, "
                "attempting to recover mapping", lb_id
            )

            # Try to recover mapping by searching LoxiLB services
            try:
                # Call get() for its mapping-recovery side effect (it scans
                # list_loadbalancers()); the returned dict is unused.
                self.get(lb_id)
                # get() recovers under the bare lb_id breadcrumb key; include it
                # in the candidates so the modification path below picks it up.
                if not self.resource_mapper.get_by_octavia_id(lb_id):
                    raise exceptions.LoxiLBResourceNotFoundException(
                        resource_type="loadbalancer", resource_id=lb_id
                    )
            except exceptions.LoxiLBResourceNotFoundException:
                # Load balancer doesn't exist, treat as create operation
                LOG.info(
                    "loxilb:Load balancer %s not found in LoxiLB, treating update as create",
                    lb_id
                )
                self.create(loadbalancer)
                return
            except exceptions.LoxiLBDriverException as e:
                # WR-02: get() may raise LoxiLBOperationException on a transient
                # list failure. Previously only ResourceNotFound was caught, so
                # such failures propagated uncaught out of update() (which is
                # not wrapped in the boundary DriverError translation). Wrap it
                # so a transient list failure becomes a clean ERROR.
                LOG.error(
                    "loxilb:Failed to recover mapping for load balancer %s "
                    "during update: %s",
                    lb_id,
                    e,
                )
                raise driver_exceptions.DriverError(
                    user_fault_string=f"Failed to update load balancer {lb_id}",
                    operator_fault_string=str(e),
                ) from e

        # Step 2: Handle specific update scenarios
        if "admin_state_up" in loadbalancer_updates:
            # D-06 (08-03): admin_state is an IN-PLACE child-rule toggle, NOT a
            # full teardown/recreate. v6.0 has no PATCH verb (path 2), so disable
            # = DELETE only the LoxiLB child rule, enable = re-POST the composite
            # (idempotent upsert keyed VIP:port:proto). The Octavia LB row + VIP
            # are ALWAYS preserved — never self.create()/self.delete(), never a
            # VIP deallocation (bug #48 / Pitfall 5). GAP-LX-022/023.
            is_up = loadbalancer_updates["admin_state_up"]
            return self._toggle_admin_state(loadbalancer, lb_id, is_up)
        else:
            # Step 3: Handle updates that require LoxiLB service modification
            # (e.g., timeout changes, algorithm changes, etc.). WR-NEW-01:
            # iterate every per-listener composite-keyed service so a
            # multi-listener LB updates ALL of its services, not just one.
            updated_listeners = _get_attr(loadbalancer, "listeners", []) or []

            if not updated_listeners:
                LOG.info(
                    "loxilb:loxilb:No relevant updates for LoxiLB on load balancer %s. Ignoring.",
                    lb_id,
                )
                return

            # Pair each listener with its composite mapping key; fall back to
            # the bare lb_id row when a per-listener row is absent (legacy /
            # recovery breadcrumb shape) so single-service LBs still update.
            for listener in updated_listeners:
                listener_id = get_listener_id(listener)
                mapping_key = self._lb_listener_mapping_key(lb_id, listener_id)
                loxilb_service_key = self.resource_mapper.get_by_octavia_id(
                    mapping_key
                )
                if not loxilb_service_key:
                    # Legacy/recovery fallback: a bare-lb_id breadcrumb row.
                    mapping_key = lb_id
                    loxilb_service_key = self.resource_mapper.get_by_octavia_id(
                        mapping_key
                    )
                if not loxilb_service_key:
                    LOG.warning(
                        "loxilb:No mapping for listener %s of load balancer %s "
                        "during update; skipping",
                        listener_id, lb_id
                    )
                    continue

                # Confirm the mapped service still exists in LoxiLB; if not,
                # clean up the stale composite row (not just the bare one) and
                # recreate the service.
                try:
                    # Pass lb_id to use management network IP for API communication
                    self.api_client.get_loadbalancer(loxilb_service_key, lb_id=lb_id)
                except exceptions.LoxiLBResourceNotFoundException:
                    LOG.error(
                        "LoxiLB service %s not found during update for LB %s "
                        "(listener %s)",
                        loxilb_service_key, lb_id, listener_id
                    )
                    # Clean up the stale mapping under the SAME key we resolved
                    # the service from (composite or legacy), so composite rows
                    # are not orphaned (WR-NEW-01).
                    self.resource_mapper.delete_resource_mapping(mapping_key)
                    # Recreate the service from the current config.
                    try:
                        _flavor = _get_attr(loadbalancer, "flavor", None) or {}
                        recreated_config = lb_to_loxilb_service_from_dict(
                            loadbalancer,
                            listener,
                            nat_mode=_resolve_nat_mode(self.config),
                            vip_mode=_resolve_vip_mode(self.config, _flavor),
                        )
                        self.api_client.create_loadbalancer(recreated_config)
                    except Exception as e:
                        LOG.error(
                            "Failed to recreate LoxiLB service for listener %s "
                            "of load balancer %s: %s",
                            listener_id, lb_id, e
                        )
                        raise driver_exceptions.DriverError(
                            user_fault_string=f"Failed to update load balancer {lb_id}",
                            operator_fault_string=str(e)
                        ) from e
                    continue

                try:
                    # M3 fix: dict-native translator replaces the old
                    # mapper forward call.
                    _flavor_u = _get_attr(loadbalancer, "flavor", None) or {}
                    updated_config = lb_to_loxilb_service_from_dict(
                        loadbalancer,
                        listener,
                        nat_mode=_resolve_nat_mode(self.config),
                        vip_mode=_resolve_vip_mode(self.config, _flavor_u),
                    )

                    # Update the service in LoxiLB
                    # Pass lb_id to use management network IP for API communication
                    self.api_client.update_loadbalancer(loxilb_service_key, updated_config)

                    # B3 fix: the store does not carry free-form metadata
                    # blobs (created_at / update_count etc.). Authoritative
                    # LB state lives in the Octavia DB; the mapping row is a
                    # key-only translation record, so there is nothing to
                    # update here beyond the row that already exists.

                    LOG.info(
                        "Successfully updated LoxiLB service %s for listener %s "
                        "(load balancer %s)",
                        loxilb_service_key, listener_id, lb_id
                    )

                except Exception as e:
                    LOG.error(
                        "Failed to update LoxiLB service %s for listener %s: %s",
                        loxilb_service_key, listener_id, e
                    )
                    raise driver_exceptions.DriverError(
                        user_fault_string=f"Failed to update load balancer {lb_id}",
                        operator_fault_string=str(e)
                    ) from e

    def delete(self, loadbalancer: Any) -> None:
        """Delete a load balancer.

        This method is called when a load balancer is deleted. In LoxiLB,
        a load balancer is defined by a service rule (VIP:port) which is
        equivalent to an Octavia listener. We use the ID mapping cache to
        find the corresponding LoxiLB services and delete them.

        :param loadbalancer: The load balancer object from Octavia.
        """
        # Handle both dictionary and object types for loadbalancer
        lb_id = None        
        lb_id = _get_attr(loadbalancer, "id") or _get_attr(loadbalancer, "loadbalancer_id")
        if not lb_id:
            LOG.error("Could not extract load balancer ID from object: %s", loadbalancer)
            return
        LOG.info("loxilb:Deleting load balancer %s", lb_id)

        # CR-03: enumerate every per-listener composite-keyed mapping
        # ("{lb_id}:{listener_id}") so a multi-listener LB tears down ALL of
        # its LoxiLB services, not just the first. Build the candidate key set
        # from the loadbalancer's listeners; always include the bare lb_id as a
        # legacy/single-service fallback for rows written before this fix.
        listeners = _get_attr(loadbalancer, "listeners", []) or []
        candidate_keys = [
            self._lb_listener_mapping_key(lb_id, get_listener_id(listener))
            for listener in listeners
        ]
        # Legacy single-key shape (pre-CR-03 rows persisted under bare lb_id).
        candidate_keys.append(lb_id)

        deleted_any = False
        for mapping_key in candidate_keys:
            loxilb_service_key = self.resource_mapper.get_by_octavia_id(mapping_key)
            if not loxilb_service_key:
                continue
            deleted_any = True
            try:
                LOG.debug("loxilb:Found LoxiLB service mapping: %s -> %s",
                    mapping_key, loxilb_service_key)
                # Delete from LoxiLB using the mapped service key
                # Pass lb_id to use management network IP for API communication
                self.api_client.delete_loadbalancer(loxilb_service_key, lb_id=lb_id)
                LOG.info("loxilb:Successfully deleted LoxiLB service %s for load balancer %s",
                    loxilb_service_key, lb_id)

            except exceptions.LoxiLBResourceNotFoundException:
                LOG.warning("LoxiLB service %s not found, may have been deleted already",
                    loxilb_service_key)
            except Exception as e:
                LOG.error("Failed to delete LoxiLB service %s: %s",
                    loxilb_service_key, e)
                # Don't re-raise, as Octavia expects delete to be idempotent
            finally:
                # Always remove the mapping, even if delete failed (B3 fix)
                self.resource_mapper.delete_resource_mapping(mapping_key)

        if not deleted_any:
            # Method 2: Fallback - try to find and delete by listener information
            LOG.warning(
                "No ID mapping found for load balancer %s, attempting fallback deletion",
                lb_id
            )
            
            # Check for listeners in the loadbalancer object
            listeners = []
            listeners = _get_attr(loadbalancer, "listeners", [])
                
            if not listeners:
                LOG.info(
                    "loxilb:loxilb:Load balancer %s has no listeners, nothing to delete in LoxiLB.",
                    lb_id,
                )
                return

            # Get VIP information
            vip = self.get_vip_address(loadbalancer)
                
            if not vip:
                LOG.warning(
                    "Load balancer %s has no VIP, cannot delete rules.",
                    lb_id,
                )
                return

            # Try to delete by reconstructing the service key from listener info
            listeners_to_process = []
            listeners_to_process = _get_attr(loadbalancer, "listeners", [])
                
            for listener in listeners_to_process:
                try:
                    LOG.debug(
                        "Processing listener %s for load balancer %s deletion",
                        get_listener_id(listener),
                        lb_id,
                    )

                    port = _get_attr(listener, "protocol_port")
                    protocol = utils.map_octavia_protocol_to_loxilb(
                        _get_attr(listener, "protocol", "")
                    )

                    if not port or not protocol:
                        LOG.error(
                            "Listener %s is missing port or protocol, cannot delete.",
                            get_listener_id(listener),
                        )
                        continue

                    # Construct the LoxiLB service key
                    fallback_service_key = utils.get_loxilb_service_key(vip, port, protocol)
                    
                    try:
                        # Check if service exists and delete it
                        # Pass lb_id to use management network IP for API communication
                        self.api_client.delete_loadbalancer(fallback_service_key, lb_id=lb_id)
                        LOG.info(
                            "Successfully deleted LoxiLB service %s (fallback method)",
                            fallback_service_key
                        )
                        # CR-03: remove the per-listener composite-keyed row.
                        self.resource_mapper.delete_resource_mapping(
                            self._lb_listener_mapping_key(
                                lb_id, get_listener_id(listener)
                            )
                        )
                    except exceptions.LoxiLBResourceNotFoundException:
                        LOG.debug(
                            "LoxiLB service %s not found (may not exist)",
                            fallback_service_key
                        )

                except Exception as e:
                    LOG.error(
                        "An unexpected error occurred while deleting rule for listener %s: %s",
                        get_listener_id(listener),
                        e,
                    )
                    # Do not re-raise, as Octavia expects delete to be idempotent.

        # Note: Status updates are now handled by the controller worker via RPC
        LOG.info("loxilb:Status updates for load balancer %s are handled by the controller worker", lb_id)

    def get(self, loadbalancer_id: str) -> Any:
        """Get load balancer details from LoxiLB.
        
        This method demonstrates how ID mapping enables efficient lookups
        of LoxiLB services using Octavia load balancer IDs.
        
        :param loadbalancer_id: The Octavia load balancer ID
        :return: Octavia-formatted load balancer dictionary
        """
        LOG.debug("Getting load balancer %s", loadbalancer_id)
        
        # Step 1: Use the store to find the LoxiLB service key (B3 fix).
        loxilb_service_key = self.resource_mapper.get_by_octavia_id(loadbalancer_id)

        if not loxilb_service_key:
            # Step 2: Fallback - search all services and try deterministic ID matching
            LOG.warning(
                "No ID mapping found for load balancer %s, searching LoxiLB services",
                loadbalancer_id
            )
            
            # Pass lb_id to use management network IP for API communication
            loxilb_services = self.api_client.list_loadbalancers(lb_id=loadbalancer_id)
            for service in loxilb_services:
                service_args = service.get("serviceArguments", {})
                
                # Generate deterministic ID to see if this service matches
                candidate_id = utils.generate_deterministic_id(
                    "loadbalancer",
                    external_ip=service_args.get("externalIP"),
                    port=service_args.get("port"),
                    protocol=service_args.get("protocol")
                )
                
                if candidate_id == loadbalancer_id:
                    loxilb_service_key = utils.get_loxilb_service_key(
                        service_args["externalIP"],
                        service_args["port"],
                        service_args["protocol"]
                    )

                    # Re-establish the mapping for future operations (B3 fix).
                    # project_id is unknown from a LoxiLB-only scan; the row is a
                    # recovery breadcrumb so an empty project_id is acceptable.
                    try:
                        self.resource_mapper.insert_resource_mapping(
                            octavia_id=loadbalancer_id,
                            project_id="",
                            octavia_resource_type="loadbalancer",
                            service_name=loxilb_service_key,
                            vip=service_args.get("externalIP"),
                            port=service_args.get("port"),
                            loxilb_collapsed_protocol=service_args.get("protocol"),
                        )
                    except IntegrityError:
                        LOG.debug(
                            "loxilb:Recovery mapping for %s already present",
                            loadbalancer_id,
                        )
                    break
        
        if not loxilb_service_key:
            raise exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer",
                resource_id=loadbalancer_id,
            )

        # Step 3: Get service details from LoxiLB
        try:
            # Pass lb_id to use management network IP for API communication
            loxilb_service = self.api_client.get_loadbalancer(loxilb_service_key, lb_id=loadbalancer_id)
        except exceptions.LoxiLBResourceNotFoundException:
            # Service was deleted from LoxiLB but mapping still exists (B3 fix)
            self.resource_mapper.delete_resource_mapping(loadbalancer_id)
            raise exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer",
                resource_id=loadbalancer_id,
            ) from None

        # Step 4: Convert the LoxiLB service dict to a flat Octavia dict (M3 fix:
        # direct extraction replaces the old mapper reverse call).
        service_args = (
            loxilb_service.get("serviceArguments", {})
            if isinstance(loxilb_service, dict)
            else {}
        )
        octavia_lb = {
            "id": loadbalancer_id,
            "vip_address": service_args.get("externalIP"),
            "listeners": [],
            "operating_status": "ONLINE",
            "provisioning_status": "ACTIVE",
            "name": service_args.get("name", ""),
        }

        # Ensure the ID matches what was requested (important for deterministic mapping)
        octavia_lb["id"] = loadbalancer_id

        return octavia_lb
    
    def get_all(self) -> Any:
        """Get all load balancers from LoxiLB.
        
        This method shows how ID mapping helps maintain consistency when
        listing all resources, and how to recover mappings for discovered services.
        
        :return: List of Octavia-formatted load balancer dictionaries
        """
        LOG.debug("Getting all load balancers from LoxiLB")
        
        try:
            # Step 1: Get all services from LoxiLB
            # Note: We don't pass a specific lb_id here since we want all load balancers
            # This will use the static endpoint configured in the LoxiLB API client
            loxilb_services = self.api_client.list_loadbalancers()
            
            octavia_lbs = []
            recovered_mappings = 0
            
            for service in loxilb_services:
                try:
                    # Step 2: Build a flat Octavia dict directly (M3 fix:
                    # direct extraction replaces loxilb_to_octavia_loadbalancer).
                    service_args = (
                        service.get("serviceArguments", {})
                        if isinstance(service, dict)
                        else {}
                    )
                    lb_id = utils.generate_deterministic_id(
                        "loadbalancer",
                        external_ip=service_args.get("externalIP"),
                        port=service_args.get("port"),
                        protocol=service_args.get("protocol"),
                    )
                    octavia_lb = {
                        "id": lb_id,
                        "vip_address": service_args.get("externalIP"),
                        "listeners": [],
                        "operating_status": "ONLINE",
                        "provisioning_status": "ACTIVE",
                        "name": service_args.get("name", ""),
                    }

                    # Step 3: Ensure mapping exists for future operations (B3 fix).
                    loxilb_service_key = utils.get_loxilb_service_key(
                        service_args["externalIP"],
                        service_args["port"],
                        service_args["protocol"]
                    )

                    # Check if mapping already exists in the store
                    existing_key = self.resource_mapper.get_by_octavia_id(lb_id)

                    if not existing_key:
                        # Create mapping for discovered service (project_id
                        # unknown from a LoxiLB-only scan — empty is acceptable
                        # for a discovery breadcrumb row).
                        try:
                            self.resource_mapper.insert_resource_mapping(
                                octavia_id=lb_id,
                                project_id="",
                                octavia_resource_type="loadbalancer",
                                service_name=loxilb_service_key,
                                vip=service_args.get("externalIP"),
                                port=service_args.get("port"),
                                loxilb_collapsed_protocol=service_args.get("protocol"),
                            )
                            recovered_mappings += 1
                        except IntegrityError:
                            LOG.debug(
                                "loxilb:Discovery mapping for %s already present",
                                lb_id,
                            )

                    octavia_lbs.append(octavia_lb)

                except Exception as e:
                    LOG.warning(f"Failed to convert LoxiLB service to Octavia format: {e}")
                    continue
            
            if recovered_mappings > 0:
                LOG.info(f"Recovered {recovered_mappings} ID mappings during list operation")
            
            LOG.debug(f"Found {len(octavia_lbs)} load balancers in LoxiLB")
            return octavia_lbs
            
        except Exception as e:
            LOG.error("loxilb: Failed to list load balancers from LoxiLB: %s", e)
            raise exceptions.LoxiLBOperationException(
                operation="list_loadbalancers",
                resource_type="loadbalancer",
                resource_id="all",
                reason=str(e)
            ) from e
            
    # L7 Policy methods
    def l7policy_create(self, l7policy: Any) -> None:
        """Create an L7 policy.

        :param l7policy: The L7 policy object from Octavia.
        """
        # Extract necessary information
        l7policy_id = _get_attr(l7policy, 'id')
        listener_id = _get_attr(l7policy, 'listener_id')
        
        LOG.info("loxilb:Creating L7 policy %s for listener %s", l7policy_id, listener_id)
        
        # The actual L7 policy creation is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 policy %s creation is handled by the controller worker", l7policy_id)
        
    def l7policy_delete(self, l7policy: Any) -> None:
        """Delete an L7 policy.

        :param l7policy: The L7 policy object from Octavia.
        """
        # Extract necessary information
        l7policy_id = _get_attr(l7policy, 'id')
        listener_id = _get_attr(l7policy, 'listener_id')
        
        LOG.info("loxilb:Deleting L7 policy %s for listener %s", l7policy_id, listener_id)
        
        # The actual L7 policy deletion is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 policy %s deletion is handled by the controller worker", l7policy_id)
        
    def l7policy_update(self, old_l7policy: Any, new_l7policy: Any) -> None:
        """Update an L7 policy.

        :param old_l7policy: The L7 policy object from Octavia before the update.
        :param new_l7policy: The L7 policy object from Octavia with the update.
        """
        # Extract necessary information
        l7policy_id = _get_attr(old_l7policy, 'id')
        listener_id = _get_attr(old_l7policy, 'listener_id')
        
        LOG.info("loxilb:Updating L7 policy %s for listener %s", l7policy_id, listener_id)
        
        # The actual L7 policy update is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 policy %s update is handled by the controller worker", l7policy_id)
    
    # L7 Rule methods
    def l7rule_create(self, l7rule: Any) -> None:
        """Create an L7 rule.

        :param l7rule: The L7 rule object from Octavia.
        """
        # Extract necessary information
        l7rule_id = _get_attr(l7rule, 'id')
        l7policy_id = _get_attr(l7rule, 'l7policy_id')
        
        LOG.info("loxilb:Creating L7 rule %s for L7 policy %s", l7rule_id, l7policy_id)
        
        # The actual L7 rule creation is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 rule %s creation is handled by the controller worker", l7rule_id)
        
    def l7rule_delete(self, l7rule: Any) -> None:
        """Delete an L7 rule.

        :param l7rule: The L7 rule object from Octavia.
        """
        # Extract necessary information
        l7rule_id = _get_attr(l7rule, 'id')
        l7policy_id = _get_attr(l7rule, 'l7policy_id')
        
        LOG.info("loxilb:Deleting L7 rule %s for L7 policy %s", l7rule_id, l7policy_id)
        
        # The actual L7 rule deletion is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 rule %s deletion is handled by the controller worker", l7rule_id)
        
    def l7rule_update(self, old_l7rule: Any, new_l7rule: Any) -> None:
        """Update an L7 rule.

        :param old_l7rule: The L7 rule object from Octavia before the update.
        :param new_l7rule: The L7 rule object from Octavia with the update.
        """
        # Extract necessary information
        l7rule_id = _get_attr(old_l7rule, 'id')
        l7policy_id = _get_attr(old_l7rule, 'l7policy_id')
        
        LOG.info("loxilb:Updating L7 rule %s for L7 policy %s", l7rule_id, l7policy_id)
        
        # The actual L7 rule update is handled by the controller worker via RPC
        # This method is just a pass-through to maintain the driver interface
        LOG.info("loxilb:L7 rule %s update is handled by the controller worker", l7rule_id)
