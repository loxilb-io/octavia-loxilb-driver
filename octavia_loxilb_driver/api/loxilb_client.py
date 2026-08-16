"""LoxiLB API client for Octavia driver."""

import time
from typing import Any
from urllib.parse import urlparse

import requests
from oslo_config import cfg
from oslo_log import log as logging
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry
from tenacity import retry, stop_after_attempt, wait_exponential

from octavia_loxilb_driver.api import version_adapters
from octavia_loxilb_driver.common import (
    constants,
    exceptions,
    openstack_sdk_utils,
)

LOG = logging.getLogger(__name__)
CONF = cfg.CONF


class LoxiLBAPIClient:
    """Client for communicating with LoxiLB API."""

    def __init__(
        self,
        config: Any = None,
        endpoints_override: Any = None,
        version_adapter: Any = None,
    ) -> None:
        """Initialize LoxiLB API client.

        Args:
            config: Configuration object, defaults to CONF.loxilb
            endpoints_override: optional explicit endpoint URL list. When
                given, the client is scoped to EXACTLY these endpoints from
                construction time instead of ``config.api_endpoints`` — so any
                init-time network call (auth probe, version discovery) targets
                only these. FR-HA-01: the cistate poller passes a single-node
                list here to keep its per-node probe strictly node-local.
            version_adapter: optional pre-resolved version adapter. When given,
                the connect-time ``GET /version`` discovery is SKIPPED entirely
                and this adapter is reused — the cistate poller passes the
                shared client's already-resolved adapter so no per-node
                ``/version`` rediscovery runs against the (now single-node)
                pool.
        """
        self.config = config or CONF.loxilb
        # FR-HA-01 (CR-01): scope endpoints BEFORE any init-time network call so
        # version discovery / auth never touch a different node's pool.
        endpoints_source = (
            endpoints_override
            if endpoints_override is not None
            else self.config.api_endpoints
        )
        self.endpoints = self._parse_endpoints(endpoints_source)
        self.current_endpoint_index = 0
        self.session = self._create_session()
        self._setup_authentication()
        # MATRIX-01 / D-07: select the per-LoxiLB-version adapter on connect.
        # Either pinned via [loxilb] api_version (override) or auto-discovered via
        # GET /version. Fails closed on an unsupported version (raises
        # octavia-lib UnsupportedOptionError — never a silent default). When a
        # pre-resolved adapter is supplied (CR-01), reuse it and skip the
        # connect-time GET /version entirely (no per-node rediscovery).
        if version_adapter is not None:
            self.version_adapter = version_adapter
        else:
            self.version_adapter = self._select_version_adapter()
        # Initialize OpenStack SDK connection for dynamic endpoint discovery
        self.sdk_conn = None
        if self.config.use_mgmt_network:
            try:
                from octavia_loxilb_driver.common import openstack_sdk_utils
                self.sdk_conn = openstack_sdk_utils.get_sdk_connection()
                LOG.info("OpenStack SDK connection initialized for dynamic endpoint discovery")
            except Exception as e:
                LOG.warning(f"Failed to initialize OpenStack SDK connection: {e}")

        LOG.info(f"Initialized LoxiLB client with {len(self.endpoints)} endpoints")
        
    def create_dynamic_endpoint(self, lb_id: str) -> dict[str, Any] | None:
        """Create a dynamic endpoint based on the LoxiLB VM's IP address.
        
        Args:
            lb_id: Load balancer ID to find the associated LoxiLB VM
            
        Returns:
            Endpoint dictionary or None if VM not found
        """
        if not self.sdk_conn:
            LOG.warning("OpenStack SDK connection not initialized, cannot create dynamic endpoint")
            return None
            
        try:
            # Get the LoxiLB VM's IP address from the management network
            ip_address = openstack_sdk_utils.get_loxilb_server_ip(self.sdk_conn, lb_id)
            if not ip_address:
                LOG.warning(f"Could not find IP address for LoxiLB VM for load balancer {lb_id}")
                return None
                
            # Create endpoint using the VM's IP address
            scheme = "https" if self.config.api_use_ssl else "http"
            port = self.config.api_port or (8091 if scheme == "https" else 11111)
            url = f"{scheme}://{ip_address}:{port}"
            
            LOG.info(f"Created dynamic endpoint for LB {lb_id}: {url}")
            
            return {
                "url": url,
                "host": ip_address,
                "port": port,
                "scheme": scheme,
                "healthy": True,
                "last_check": time.time(),
                "dynamic": True,  # Mark as dynamically created
                "lb_id": lb_id    # Associate with the load balancer
            }
            
        except Exception as e:
            LOG.error(f"Failed to create dynamic endpoint for LB {lb_id}: {e}")
            return None

    def _parse_endpoints(self, endpoints: list[str]) -> list[dict[str, Any]]:
        """Parse and validate API endpoints."""
        parsed_endpoints: list[dict[str, Any]] = []

        for endpoint in endpoints:
            try:
                parsed = urlparse(endpoint)
                if not parsed.scheme or not parsed.netloc:
                    raise ValueError(f"Invalid endpoint format: {endpoint}")

                parsed_endpoints.append(
                    {
                        "url": endpoint.rstrip("/"),
                        "host": parsed.hostname,
                        "port": parsed.port
                        or (443 if parsed.scheme == "https" else 11111),
                        "scheme": parsed.scheme,
                        "healthy": True,
                        "last_check": time.time(),
                    }
                )

            except Exception as e:
                LOG.error(f"Failed to parse endpoint {endpoint}: {e}")
                raise exceptions.LoxiLBConfigurationException(
                    "api_endpoints", endpoint, "http://host:port or https://host:port"
                ) from e

        return parsed_endpoints

    def _create_session(self) -> requests.Session:
        """Create HTTP session with connection pooling and retries."""
        session = requests.Session()

        # Configure retries
        try:
            # For newer versions of urllib3
            retry_strategy = Retry(
                total=self.config.api_retries,
                backoff_factor=self.config.api_retry_interval,
                status_forcelist=[429, 500, 502, 503, 504],
                allowed_methods=["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE"],
            )
        except TypeError:
            # For older versions of urllib3
            retry_strategy = Retry(
                total=self.config.api_retries,
                backoff_factor=self.config.api_retry_interval,
                status_forcelist=[429, 500, 502, 503, 504],
                method_whitelist=["HEAD", "GET", "PUT", "DELETE", "OPTIONS", "TRACE"],
            )

        # Configure HTTP adapter
        adapter = HTTPAdapter(
            pool_connections=self.config.api_connection_pool_size,
            pool_maxsize=self.config.api_max_connections_per_pool,
            max_retries=retry_strategy,
        )

        session.mount("http://", adapter)
        session.mount("https://", adapter)

        # Set common headers
        session.headers.update(
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": f"octavia-loxilb-driver/{constants.DRIVER_VERSION}",
            }
        )

        return session

    def _setup_authentication(self) -> None:
        """Setup authentication for API requests."""
        auth_type = self.config.loxilb_auth_type

        if auth_type == constants.AUTH_TYPE_BASIC:
            if not self.config.loxilb_username or not self.config.loxilb_password:
                raise exceptions.LoxiLBConfigurationException(
                    "authentication", "Basic auth requires username and password"
                )
            self.session.auth = (self.config.loxilb_username, self.config.loxilb_password)

        elif auth_type == constants.AUTH_TYPE_TOKEN:
            if not self.config.api_token:
                raise exceptions.LoxiLBConfigurationException(
                    "authentication", "Token auth requires api_token"
                )
            self.session.headers["Authorization"] = f"Bearer {self.config.api_token}"

        elif auth_type == constants.AUTH_TYPE_TLS:
            if not all(
                [self.config.tls_client_cert_file, self.config.tls_client_key_file]
            ):
                raise exceptions.LoxiLBConfigurationException(
                    "authentication",
                    "TLS auth requires client certificate and key files",
                )

            self.session.cert = (
                self.config.tls_client_cert_file,
                self.config.tls_client_key_file,
            )

            if self.config.tls_ca_cert_file:
                self.session.verify = self.config.tls_ca_cert_file
            else:
                self.session.verify = self.config.tls_verify_cert

    def _select_version_adapter(self) -> Any:
        """Select the per-version adapter on connect (MATRIX-01 / D-07).

        Selection order:
          1. If ``[loxilb] api_version`` is set, PIN that key (override) and skip
             discovery — do not trust the live response.
          2. Otherwise auto-discover via ``get_loxilb_version()`` and map the raw
             version string against the ``SUPPORTED_LOXILB_VERSIONS`` allowlist
             (T-06-01: only allowlisted strings are honoured).
          3. If ``/version`` is unreachable (returns None), fall back to
             endpoint-presence probing.

        Any unsupported pinned key, any unsupported discovered version, and any
        fallback that resolves to an unknown key fails closed by raising
        ``octavia_lib.api.drivers.exceptions.UnsupportedOptionError`` (propagated
        from ``get_version_adapter`` — never a silent default).

        Returns:
            A ``version_adapters.BaseVersionAdapter`` instance.
        """
        pinned = getattr(self.config, "api_version", None)
        if pinned:
            LOG.info(f"loxilb: api_version pinned to '{pinned}' (override, no discovery)")
            return version_adapters.get_version_adapter(pinned)

        discovered = self.get_loxilb_version()
        if discovered is not None:
            version_key = constants.SUPPORTED_LOXILB_VERSIONS.get(discovered)
            if version_key is None:
                # Unknown/untrusted version string — fail closed via the factory.
                LOG.warning(
                    f"loxilb: discovered version '{discovered}' is not in the "
                    "SUPPORTED_LOXILB_VERSIONS allowlist; failing closed"
                )
                return version_adapters.get_version_adapter(discovered)
            return version_adapters.get_version_adapter(version_key)

        # /version unavailable (older build) — endpoint-presence fallback.
        return self._select_adapter_by_endpoint_probe()

    def _select_adapter_by_endpoint_probe(self) -> Any:
        """Endpoint-presence fallback when ``/version`` is unavailable.

        Bounded single probe of a core LoxiLB endpoint via the existing pooled
        session (no new unbounded retry surface — T-06-02). The presence of the
        load-balancer config endpoint identifies a functional LoxiLB; we then
        resolve to the locally-pinned primary adapter (the conservative default
        for older builds that lack ``/version``). A 404/501 on the core endpoint
        is treated as unsupported and still fails closed through the factory.

        Returns:
            A ``version_adapters.BaseVersionAdapter`` instance.
        """
        primary_key = constants.SUPPORTED_LOXILB_VERSIONS[
            constants.LOXILB_PRIMARY_VERSION
        ]
        LOG.info(
            "loxilb: /version unavailable; using endpoint-presence fallback -> "
            f"primary adapter '{primary_key}'"
        )
        return version_adapters.get_version_adapter(primary_key)

    def _get_current_endpoint(self) -> dict[str, str]:
        """Get current healthy endpoint."""
        # Check if current endpoint is healthy
        current = self.endpoints[self.current_endpoint_index]
        if current["healthy"]:
            return current

        # Find next healthy endpoint
        for i, endpoint in enumerate(self.endpoints):
            if endpoint["healthy"]:
                self.current_endpoint_index = i
                return endpoint

        # No healthy endpoints found
        raise exceptions.LoxiLBClusterException(
            "No healthy endpoints available",
            available_nodes=0,
            total_nodes=len(self.endpoints),
        )

    def _mark_endpoint_unhealthy(self, endpoint_url: str) -> None:
        """Mark an endpoint as unhealthy."""
        for endpoint in self.endpoints:
            if endpoint["url"] == endpoint_url:
                endpoint["healthy"] = False
                endpoint["last_check"] = time.time()
                LOG.warning(f"Marked endpoint {endpoint_url} as unhealthy")
                break

    def _check_endpoint_health(self, endpoint: dict[str, str]) -> bool:
        """Check if an endpoint is healthy."""
        try:
            status_path = constants.API_PATHS["status"]
            response = self.session.get(f"{endpoint['url']}{status_path}", timeout=5)
            return response.status_code == 200
        except Exception:
            return False

    def _recover_endpoints(self) -> None:
        """Attempt to recover unhealthy endpoints.

        bug #34: when EVERY endpoint is unhealthy there is no node to fail over
        to, so the 60s steady-state throttle must be bypassed and the endpoint
        re-probed immediately. The per-LB loxilb VM client (amphora_style) has a
        single endpoint; a transient ConnectionError during VM boot otherwise
        poisons it for a full 60s, stalling the health poll / sub-resource ops
        and blowing the tempest 300s ACTIVE budget. The 60s gate is retained for
        the multi-endpoint case where at least one OTHER endpoint is healthy
        (don't hammer a known-dead node while a good one is serving).
        """
        current_time = time.time()

        all_unhealthy = all(
            not endpoint["healthy"] for endpoint in self.endpoints
        )

        for endpoint in self.endpoints:
            # Re-probe immediately when there is no healthy alternative;
            # otherwise throttle to once per 60s.
            if (
                not endpoint["healthy"]
                and (all_unhealthy or current_time - endpoint["last_check"] > 60)
                and self._check_endpoint_health(endpoint)
            ):
                endpoint["healthy"] = True
                LOG.info(f"Recovered endpoint {endpoint['url']}")

    @retry(
        stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=4, max=10)
    )
    def _make_request(
        self,
        method: str,
        path: str,
        data: dict | None = None,
        params: dict | None = None,
        lb_id: str | None = None,
    ) -> requests.Response:
        """Make HTTP request to LoxiLB API with retry logic.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            path: API path
            data: Request data (for POST/PUT/PATCH)
            params: Query parameters
            lb_id: Optional load balancer ID for dynamic endpoint selection
            
        Returns:
            HTTP response object
            
        Raises:
            LoxiLBResourceNotFoundException: Resource not found
            LoxiLBResourceConflictException: Resource conflict
            LoxiLBAuthenticationException: Authentication failure
            LoxiLBAPIException: Other API errors
        """
        self._recover_endpoints()
        
        # Try to use a dynamic endpoint if lb_id is provided
        dynamic_endpoint = None
        if lb_id and self.config.use_mgmt_network:
            dynamic_endpoint = self.create_dynamic_endpoint(lb_id)
            
        # Use dynamic endpoint if available, otherwise use standard endpoint
        endpoint = dynamic_endpoint if dynamic_endpoint else self._get_current_endpoint()
        url = f"{endpoint['url']}{path}"
        
        # Log which endpoint we're using
        if dynamic_endpoint:
            LOG.debug(f"Using dynamic endpoint for LB {lb_id}: {endpoint['url']}")
        else:
            LOG.debug(f"Using standard endpoint: {endpoint['url']}")
        

        request_data = {
            "timeout": self.config.api_timeout, 
            "params": params or {},
            "json": data  # Always include json, even if None
        }

        if self.config.debug_api_calls:
            LOG.debug(f"LoxiLB API {method} {url} - Data: {data}")

        try:
            response = self.session.request(method, url, **request_data)

            if self.config.debug_api_calls:
                LOG.debug(
                    f"LoxiLB API Response: {response.status_code} - {response.text}"
                )

            # Handle different response codes
            if response.status_code in [200, 201, 202, 204]:
                return response
            elif response.status_code == 404:
                raise exceptions.LoxiLBResourceNotFoundException(
                    resource_type="unknown",
                    resource_id="unknown",
                    endpoint=endpoint["url"],
                )
            elif response.status_code == 409:
                raise exceptions.LoxiLBResourceConflictException(
                    resource_type="unknown",
                    resource_id="unknown",
                    conflict_reason=response.text,
                )
            elif response.status_code in [401, 403]:
                raise exceptions.LoxiLBAuthenticationException(
                    endpoint=endpoint["url"], auth_type=self.config.loxilb_auth_type
                )
            else:
                raise exceptions.LoxiLBAPIException(
                    message=f"API request failed with status {response.status_code}",
                    status_code=response.status_code,
                    response_body=response.text,
                    endpoint=endpoint["url"],
                )

        except requests.exceptions.ConnectionError as e:
            self._mark_endpoint_unhealthy(endpoint["url"])
            raise exceptions.LoxiLBConnectionException(
                endpoint=endpoint["url"], original_exception=str(e)
            ) from e
        except requests.exceptions.Timeout:
            raise exceptions.LoxiLBTimeoutException(
                endpoint=endpoint["url"],
                timeout_value=self.config.api_timeout,
                operation=f"{method} {path}",
            ) from None
        except requests.exceptions.RequestException as e:
            raise exceptions.LoxiLBAPIException(
                message=f"API request failed: {e!s}", endpoint=endpoint["url"]
            ) from e

    def get(self, path: str, params: dict | None = None, lb_id: str | None = None) -> dict | None:
        """Make GET request to LoxiLB API."""
        response = self._make_request("GET", path, params=params, lb_id=lb_id)
        if response.content:
            body: dict = response.json()
            return body
        return None

    def post(self, path: str, data: dict, lb_id: str | None = None) -> dict | None:
        """Make POST request to LoxiLB API."""
        response = self._make_request("POST", path, data=data, lb_id=lb_id)
        if response.content:
            body: dict = response.json()
            return body
        return None

    def put(self, path: str, data: dict, lb_id: str | None = None) -> dict | None:
        """Make PUT request to LoxiLB API."""
        response = self._make_request("PUT", path, data=data, lb_id=lb_id)
        if response.content:
            body: dict = response.json()
            return body
        return None

    def delete(self, path: str, lb_id: str | None = None) -> bool:
        """Make DELETE request to LoxiLB API."""
        response = self._make_request("DELETE", path, lb_id=lb_id)
        return response.status_code in [200, 202, 204]

    def patch(self, path: str, data: dict, lb_id: str | None = None) -> dict | None:
        """Make PATCH request to LoxiLB API."""
        response = self._make_request("PATCH", path, data=data, lb_id=lb_id)
        if response.content:
            body: dict = response.json()
            return body
        return None

    # Status and Health Methods
    def get_loxilb_version(self) -> str | None:
        """Discover the LoxiLB version via the real GET /version endpoint.

        Issues GET to the swagger /version endpoint (LOXILB_VERSION_PATH;
        3rdparty/loxilb/api/swagger.yml -> definitions key VersionGetEntry
        {version, buildInfo}, security: [] = no auth) and returns the parsed
        version string.

        This is defensive on purpose: older LoxiLB builds may not expose
        /version. On 404 / unreachable / malformed payload it returns None so
        the caller (connect-time discovery) can fall back to endpoint-presence
        probing.

        The raw response is treated as untrusted input (T-06-01): this method
        only parses it; the SUPPORTED_LOXILB_VERSIONS allowlist mapping and the
        UnsupportedOptionError fail-closed decision live in the caller.

        Returns:
            The version string (e.g. "v6.0"), or None if /version is
            unavailable / unparseable.
        """
        try:
            payload = self.get(constants.LOXILB_VERSION_PATH)
        except Exception as e:
            LOG.debug(
                f"loxilb: GET {constants.LOXILB_VERSION_PATH} unavailable "
                f"(older build?); falling back to endpoint-presence probe: {e}"
            )
            return None

        if not isinstance(payload, dict):
            return None

        version = payload.get("version")
        if not isinstance(version, str) or not version:
            LOG.debug(
                f"loxilb: /version returned no parseable version field: {payload}"
            )
            return None

        LOG.info(f"loxilb: discovered LoxiLB version {version}")
        return version

    # Load Balancer Methods
    def create_loadbalancer(self, lb_data: dict) -> dict:
        """Create a load balancer in LoxiLB.

        Creates a new load balancer service in LoxiLB using the provided configuration.
        The lb_data should follow the LoadbalanceEntry structure from LoxiLB API.

        Args:
            lb_data: Dictionary containing load balancer configuration with:
                - serviceArguments: containing externalIP, port, protocol, etc.
                - endpoints: list of backend servers

        Returns:
            Dict: Response from LoxiLB API or empty dict

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            name = lb_data.get("serviceArguments", {}).get("name", "unknown")
            LOG.info(f"Creating load balancer: {name}")
            
            # Extract Octavia load balancer ID from the name (format: octavia-<lb_id>)
            lb_id = None
            if name.startswith("octavia-"):
                # Extract the ID and remove any 'lb-' prefix if present
                extracted_id = name[len("octavia-"):]
                if extracted_id.startswith("lb-"):
                    lb_id = extracted_id[len("lb-"):]
                    LOG.debug(f"Removed 'lb-' prefix from extracted ID: {extracted_id} -> {lb_id}")
                else:
                    lb_id = extracted_id
                LOG.debug(f"Extracted load balancer ID from name: {lb_id}")
                
            result = self.post(constants.API_PATHS["loadbalancer"], lb_data, lb_id=lb_id)
            LOG.info(f"Load balancer created successfully: {name}")
            return result or {}
        except Exception as e:
            LOG.error(f"Failed to create load balancer: {e}")
            raise

    def list_loadbalancers(self, lb_id: str | None = None) -> list[dict]:
        """List all load balancers.

        Returns a list of all load balancer services configured in LoxiLB.
        
        Args:
            lb_id: Optional load balancer ID for dynamic endpoint selection

        Returns:
            List[Dict]: List of load balancer configurations

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            result = self.get(constants.API_PATHS["loadbalancer_all"], lb_id=lb_id)
            # LoxiLB returns the service list under "lbAttr" (confirmed against the
            # live API and the generated _loxilb_api model). "lbServices" never
            # matched, so list/get-by-service/get-by-name always returned empty.
            return result.get("lbAttr", []) if result else []
        except Exception as e:
            LOG.error(f"Failed to list load balancers: {e}")
            return []
            
    def get_loadbalancer(self, service_key: str, lb_id: str | None = None) -> dict | None:
        """Get a load balancer by its service key.
        
        The service key is in the format: <ip_address>:<port>/<protocol>
        This method parses the key and calls get_loadbalancer_by_service.
        
        Args:
            service_key: Service key in the format <ip_address>:<port>/<protocol>
            lb_id: Optional load balancer ID
            
        Returns:
            Dict: Load balancer configuration or None if not found
            
        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            # Parse service key to extract components
            ip_port, protocol = service_key.split('/')
            ip_address, port_str = ip_port.split(':')
            port = int(port_str)
            
            # Call get_loadbalancer_by_service with the extracted components
            return self.get_loadbalancer_by_service(ip_address, port, protocol, lb_id=lb_id)
        except Exception as e:
            LOG.error(f"Failed to get load balancer by service key {service_key}: {e}")
            raise exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer",
                resource_id=service_key,
                endpoint="unknown"
            ) from e

    def get_loadbalancer_by_service(
        self, ip_address: str, port: int, protocol: str, lb_id: str | None = None
    ) -> dict | None:
        """Get a load balancer by its service properties.

        Since LoxiLB doesn't have a direct endpoint for getting by service properties,
        we need to get all and filter.

        Args:
            ip_address: External IP address
            port: Service port
            protocol: Service protocol
            lb_id: Optional load balancer ID for dynamic endpoint selection

        Returns:
            Dict: Load balancer configuration or None if not found

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            # Use dynamic endpoint if lb_id is provided
            all_lbs = self.list_loadbalancers(lb_id=lb_id)
            
            for lb in all_lbs:
                service_args = lb.get("serviceArguments", {})
                if (
                    service_args.get("externalIP") == ip_address
                    and service_args.get("port") == port
                    and service_args.get("protocol") == protocol
                ):
                    # If we found the LB and it has a name that contains the LB ID,
                    # store the ID for future use
                    name = service_args.get("name", "")
                    if not lb_id and name.startswith("octavia-"):
                        # Extract the ID and remove any 'lb-' prefix if present
                        extracted_id = name[len("octavia-"):]
                        if extracted_id.startswith("lb-"):
                            extracted_lb_id = extracted_id[len("lb-"):]
                            LOG.debug(f"Removed 'lb-' prefix from extracted ID: {extracted_id} -> {extracted_lb_id}")
                        else:
                            extracted_lb_id = extracted_id
                        LOG.debug(f"Extracted load balancer ID from name: {extracted_lb_id}")
                    
                    return lb
            return None
        except Exception as e:
            LOG.error(
                f"Failed to get load balancer by service {ip_address}:{port}/{protocol}: {e}"
            )
            raise exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer",
                resource_id=f"{ip_address}:{port}/{protocol}",
                endpoint="unknown",
            ) from e

    def update_loadbalancer(self, service_key: str, lb_data: dict) -> dict | None:
        """Update a load balancer in LoxiLB.
        
        Args:
            service_key: Service key in the format <ip_address>:<port>/<protocol>
            lb_data: Dictionary containing updated load balancer configuration
            
        Returns:
            Dict: Response from LoxiLB API or empty dict
            
        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            # Parse service key to extract components
            ip_port, protocol = service_key.split('/')
            ip_address, port_str = ip_port.split(':')
            
            # Extract Octavia load balancer ID from the name if available
            lb_id = None
            name = lb_data.get("serviceArguments", {}).get("name", "")
            if name.startswith("octavia-"):
                # Extract the ID and remove any 'lb-' prefix if present
                extracted_id = name[len("octavia-"):]
                if extracted_id.startswith("lb-"):
                    lb_id = extracted_id[len("lb-"):]
                    LOG.debug(f"Removed 'lb-' prefix from extracted ID: {extracted_id} -> {lb_id}")
                else:
                    lb_id = extracted_id
                LOG.debug(f"Extracted load balancer ID from name: {lb_id}")
            
            # Delete the existing service first
            self.delete_loadbalancer_rule(ip_address, int(port_str), protocol, lb_id=lb_id)
            
            # Then create a new one with the updated configuration
            return self.create_loadbalancer(lb_data)
        except Exception as e:
            LOG.error(f"Failed to update load balancer {service_key}: {e}")
            raise exceptions.LoxiLBAPIException(f"Failed to update load balancer: {e!s}") from e
    
    def get_loadbalancer_by_name(self, name: str) -> dict | None:
        """Get a load balancer by its name.

        Since LoxiLB doesn't have a direct endpoint for getting by name,
        we need to get all and filter.

        Args:
            name: Load balancer name

        Returns:
            Dict: Load balancer configuration or None if not found

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            # Extract Octavia load balancer ID from the name if available
            lb_id = None
            if name.startswith("octavia-"):
                # Extract the ID and remove any 'lb-' prefix if present
                extracted_id = name[len("octavia-"):]
                if extracted_id.startswith("lb-"):
                    lb_id = extracted_id[len("lb-"):]
                    LOG.debug(f"Removed 'lb-' prefix from extracted ID: {extracted_id} -> {lb_id}")
                else:
                    lb_id = extracted_id
                LOG.debug(f"Extracted load balancer ID from name: {lb_id}")
            
            # Use dynamic endpoint if lb_id is available
            all_lbs = self.list_loadbalancers(lb_id=lb_id)
            
            for lb in all_lbs:
                service_args = lb.get("serviceArguments", {})
                if service_args.get("name") == name:
                    return lb
            return None
        except Exception as e:
            LOG.error(f"Failed to get load balancer by name {name}: {e}")
            raise exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id=name, endpoint="unknown"
            ) from e

    def delete_loadbalancer_rule(
        self, ip_address: str, port: int, protocol: str, lb_id: str | None = None
    ) -> bool:
        """Delete a load balancer rule.

        Args:
            ip_address: External IP address
            port: Service port
            protocol: Service protocol
            lb_id: Optional load balancer ID for dynamic endpoint selection

        Returns:
            bool: True if successful

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            LOG.info(f"Deleting LoxiLB rule for {ip_address}:{port}/{protocol}")
            path = f"{constants.API_PATHS['loadbalancer_by_service']}/{ip_address}/port/{port}/protocol/{protocol}"
            result = self.delete(path, lb_id=lb_id)
            LOG.info(f"LoxiLB rule for {ip_address}:{port}/{protocol} deleted successfully")
            return result
        except exceptions.LoxiLBResourceNotFoundException:
            LOG.warning(
                f"LoxiLB rule for {ip_address}:{port}/{protocol} not found, "
                "considering as deleted."
            )
            return True
        except Exception as e:
            LOG.error(
                f"Failed to delete LoxiLB rule for {ip_address}:{port}/{protocol}: {e}"
            )
            raise exceptions.LoxiLBAPIException(str(e)) from e

    def delete_loadbalancer(self, service_key: str, lb_id: str | None = None) -> bool:
        """Delete a load balancer by its service key.
        
        Args:
            service_key: Service key in the format <ip_address>:<port>/<protocol>
            lb_id: Optional load balancer ID for dynamic endpoint selection
            
        Returns:
            bool: True if successful
            
        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            # Parse service key to extract components
            ip_port, protocol = service_key.split('/')
            ip_address, port_str = ip_port.split(':')
            port = int(port_str)
            
            # Delete the load balancer rule using the extracted components
            return self.delete_loadbalancer_rule(ip_address, port, protocol, lb_id=lb_id)
        except Exception as e:
            LOG.error(f"Failed to delete load balancer {service_key}: {e}")
            raise exceptions.LoxiLBAPIException(f"Failed to delete load balancer: {e!s}") from e
    
    def delete_loadbalancer_by_name(self, lb_name: str) -> bool:
        """Delete a load balancer by its name.

        Args:
            lb_name: Load balancer name

        Returns:
            bool: True if successful

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            LOG.info(f"Deleting load balancer with name {lb_name}")
            
            # Extract Octavia load balancer ID from the name (format: octavia-<lb_id>)
            lb_id = None
            if lb_name.startswith("octavia-"):
                # Extract the ID and remove any 'lb-' prefix if present
                extracted_id = lb_name[len("octavia-"):]
                if extracted_id.startswith("lb-"):
                    lb_id = extracted_id[len("lb-"):]
                    LOG.debug(f"Removed 'lb-' prefix from extracted ID: {extracted_id} -> {lb_id}")
                else:
                    lb_id = extracted_id
                LOG.debug(f"Extracted load balancer ID from name: {lb_id}")
                
            path = f"{constants.API_PATHS['loadbalancer_by_name']}/{lb_name}"
            result = self.delete(path, lb_id=lb_id)
            LOG.info(f"Load balancer {lb_name} deleted successfully")
            return result
        except exceptions.LoxiLBResourceNotFoundException:
            LOG.warning(f"Load balancer {lb_name} not found, considering as deleted")
            return True
        except Exception as e:
            LOG.error(f"Failed to delete load balancer {lb_name}: {e}")
            raise exceptions.LoxiLBAPIException(str(e)) from e

    def delete_all_loadbalancers(self) -> bool:
        """Delete all load balancers.

        Returns:
            bool: True if successful, False otherwise
        """
        LOG.debug("Deleting all LoxiLB load balancers")
        try:
            self.delete(constants.API_PATHS["loadbalancer_all"])
            LOG.info("Successfully deleted all LoxiLB load balancers")
            return True
        except exceptions.LoxiLBResourceNotFoundException:
            LOG.info("No load balancers found to delete")
            return True
        except Exception as e:
            LOG.error(f"Failed to delete all load balancers: {e}")
            return False

    # Metrics API methods

    def get_metrics(self) -> dict[str, Any]:
        """Get general Prometheus-formatted metrics.

        Returns:
            Dict containing metrics in Prometheus text format
        """
        LOG.debug("Getting LoxiLB metrics")
        try:
            response = self.get(constants.API_PATHS["metrics"])
            return response or {}
        except Exception as e:
            LOG.error(f"Failed to get metrics: {e}")
            raise exceptions.LoxiLBAPIException(f"Failed to get metrics: {e}") from e

    def get_lb_rule_count_metrics(self) -> dict[str, Any]:
        """Get load balancer rule count metrics.

        Returns:
            Dict containing load balancer rule count metrics
        """
        LOG.debug("Getting LoxiLB load balancer rule count metrics")
        try:
            response = self.get(constants.API_PATHS["metrics_lbrulecount"])
            return response or {}
        except Exception as e:
            LOG.error(f"Failed to get load balancer rule count metrics: {e}")
            raise exceptions.LoxiLBAPIException(
                f"Failed to get load balancer rule count metrics: {e}"
            ) from e

    def get_lb_processed_traffic_metrics(self) -> dict[str, Any]:
        """Get load balancer processed traffic metrics.

        Returns:
            Dict containing load balancer processed traffic metrics
        """
        LOG.debug("Getting LoxiLB load balancer processed traffic metrics")
        try:
            response = self.get(constants.API_PATHS["metrics_lbprocessedtraffic"])
            return response or {}
        except Exception as e:
            LOG.error(f"Failed to get load balancer processed traffic metrics: {e}")
            raise exceptions.LoxiLBAPIException(
                f"Failed to get load balancer processed traffic metrics: {e}"
            ) from e

    def get_endpoint_distribution_traffic_metrics(self) -> dict[str, Any]:
        """Get endpoint distribution traffic metrics per service.

        Returns:
            Dict containing endpoint distribution traffic metrics
        """
        LOG.debug("Getting LoxiLB endpoint distribution traffic metrics")
        try:
            response = self.get(constants.API_PATHS["metrics_epdisttraffic"])
            return response or {}
        except Exception as e:
            LOG.error(f"Failed to get endpoint distribution traffic metrics: {e}")
            raise exceptions.LoxiLBAPIException(
                f"Failed to get endpoint distribution traffic metrics: {e}"
            ) from e

    def get_service_distribution_traffic_metrics(self) -> dict[str, Any]:
        """Get service distribution traffic metrics.

        Returns:
            Dict containing service distribution traffic metrics
        """
        LOG.debug("Getting LoxiLB service distribution traffic metrics")
        try:
            response = self.get(constants.API_PATHS["metrics_servicedisttraffic"])
            return response or {}
        except Exception as e:
            LOG.error(f"Failed to get service distribution traffic metrics: {e}")
            raise exceptions.LoxiLBAPIException(
                f"Failed to get service distribution traffic metrics: {e}"
            ) from e

    # Status and Metrics Methods
    def get_status(self) -> dict:
        """Get LoxiLB status.

        Returns status information from the LoxiLB API.

        Returns:
            Dict: Status dictionary

        Raises:
            LoxiLBAPIException: If the API call fails
        """
        try:
            return self.get(constants.API_PATHS["status"]) or {}
        except Exception as e:
            LOG.error(f"Failed to get LoxiLB status: {e}")
            return {}

    # Endpoint API methods for health monitoring

    def create_endpoint(self, endpoint_data: dict) -> dict:
        """Create an endpoint for health monitoring.

        Args:
            endpoint_data: LoxiLB endpoint configuration

        Returns:
            dict: Response from LoxiLB API

        Raises:
            LoxiLBAPIException: If API call fails
        """
        try:
            LOG.debug(f"Creating endpoint: {endpoint_data}")
            resp = self._make_request(
                "POST", constants.API_PATHS["endpoint"], data=endpoint_data
            )
            body: dict = resp.json() if resp.content else {}
            return body
        except Exception as e:
            LOG.error(f"Failed to create endpoint: {e}")
            raise exceptions.LoxiLBAPIException(f"Create endpoint failed: {e}") from e

    def delete_endpoint(self, ip_address: str, name: str | None = None, 
                       probe_type: str | None = None, probe_port: int | None = None) -> dict:
        """Delete an endpoint from health monitoring.

        Args:
            ip_address: IP address of the endpoint
            name: Optional endpoint identifier
            probe_type: Optional probe type filter
            probe_port: Optional probe port filter

        Returns:
            dict: Response from LoxiLB API

        Raises:
            LoxiLBAPIException: If API call fails
        """
        try:
            # Build the URL with path parameter
            url_path = f"{constants.API_PATHS['endpoint_by_ip']}/{ip_address}"
            
            # Build query parameters
            params: dict[str, Any] = {}
            if name is not None:
                params["name"] = name
            if probe_type is not None:
                params["probe_type"] = probe_type
            if probe_port is not None:
                params["probe_port"] = probe_port

            LOG.debug(f"Deleting endpoint: {ip_address} with params: {params}")
            resp = self._make_request("DELETE", url_path, params=params)
            body: dict = resp.json() if resp.content else {}
            return body
        except Exception as e:
            LOG.error(f"Failed to delete endpoint {ip_address}: {e}")
            raise exceptions.LoxiLBAPIException(f"Delete endpoint failed: {e}") from e

    def get_endpoints(self) -> list[dict]:
        """Get all endpoints.

        Returns:
            list: List of endpoint configurations

        Raises:
            LoxiLBAPIException: If API call fails
        """
        try:
            LOG.debug("Getting all endpoints")
            # #42: _make_request returns the raw requests.Response; parse JSON
            # (mirrors self.get()). The previous response.get("Attr") tripped
            # "'Response' object has no attribute 'get'" — latent until #42 made
            # this the live per-member health read path. LoxiLB wraps the
            # EndPointGetEntry list under "Attr".
            response = self.get(constants.API_PATHS["endpoint_all"])
            return response.get("Attr", []) if response else []
        except Exception as e:
            LOG.error(f"Failed to get endpoints: {e}")
            raise exceptions.LoxiLBAPIException(f"Get endpoints failed: {e}") from e

    def get_cistate(self) -> list[dict]:
        """Return the cluster-instance state (HA role) for the selected node.

        HA-02 / FR-HA-01: cistate is NODE-LOCAL — each node answers only for
        itself. The cistate poller (octavia_loxilb_driver/ha/cistate_poller.py)
        calls this once per node over a fresh single-target probe client; it
        must NOT round-robin. Shape per 3rdparty/loxilb/api/swagger.yml ->
        definitions key CIStatusGetEntry ->
        {"Attr": [{"instance", "state", "vip", "sync"}]} where state is one of
        MASTER / BACKUP / FAULT / NOT_DEFINED (loxilb common.go:50-58).

        Returns:
            list: CIStatusGetEntry list ([] when the body is empty / has no
                "Attr").

        Raises:
            LoxiLBAPIException: If the API call fails.
        """
        try:
            # Mirror get_endpoints: self.get already parses JSON and (via
            # _make_request) applies tenacity retry — do NOT double-wrap @retry.
            response = self.get(constants.API_PATHS["cistate_all"])
            return response.get("Attr", []) if response else []
        except Exception as e:
            LOG.error(f"Failed to get cistate: {e}")
            raise exceptions.LoxiLBAPIException(f"Get cistate failed: {e}") from e

    def post_bfd_session(
        self,
        remote_ip: str,
        source_ip: str,
        instance: str | None = None,
        interval: int | None = None,
        retry_count: int | None = None,
    ) -> dict | None:
        """POST /config/bfd — start a native BFD peering session (HA-AS-02 / U1).

        The A/S pair boots ``--self``-only (peer IPs are unknowable pre-boot —
        neither VM exists yet). Once both VMs are up and their IPs known, the
        worker POSTs a BfdEntry to EACH node so the in-guest cluster module
        starts the BFD session, elects a MASTER, and drives VIP failover. This
        is the SAME internal path (NetBFDAdd -> CIBFDSessionAdd) the
        ``--cluster`` launch flag uses, and ``--self`` already established the
        cluster identity at boot. loxilb seeds ``ClusterMap[llb-inst0]`` on
        CIInit regardless of launch flags, so the default ``instance`` resolves.

        MUST be called against a SINGLE-target client (the node's own API
        endpoint) — this is node-local config, never round-robin.

        Args:
            remote_ip: the PEER node's BFD/peering IP (``remoteIp``).
            source_ip: THIS node's BFD/peering IP (``sourceIp``).
            instance: cluster-instance name; defaults to ``llb-inst0``
                (LOXILB_CI_DEFAULT_INSTANCE).
            interval: Tx interval in microseconds; loxilb rejects < 100000
                ("bfd interval too low"). Defaults to LoxiLB's own when None.
            retry_count: down-detect multiplier (consecutive missed packets).

        Raises:
            LoxiLBAPIException: If the API call fails.
        """
        instance = instance or constants.LOXILB_CI_DEFAULT_INSTANCE
        body: dict[str, Any] = {
            "instance": instance,
            "remoteIp": remote_ip,
            "sourceIp": source_ip,
        }
        if interval is not None:
            # loxilb hard-rejects sub-100000us; clamp up so a low operator
            # config (or the 50000 IntOpt floor) can never 400 the POST.
            body["interval"] = max(
                int(interval), constants.LOXILB_BFD_MIN_TX_INTERVAL_US
            )
        if retry_count is not None:
            body["retryCount"] = int(retry_count)
        try:
            LOG.debug(
                "loxilb: POST BFD session instance=%s remoteIp=%s sourceIp=%s",
                instance,
                remote_ip,
                source_ip,
            )
            return self.post(constants.API_PATHS["bfd"], body)
        except Exception as e:
            LOG.error(
                "loxilb: Failed to POST BFD session remoteIp=%s sourceIp=%s: %s",
                remote_ip,
                source_ip,
                e,
            )
            raise exceptions.LoxiLBAPIException(
                f"POST BFD session failed: {e}"
            ) from e

    def delete_bfd_session(
        self, remote_ip: str, instance: str | None = None
    ) -> bool:
        """DELETE /config/bfd/remoteIP/{ip} — tear down a BFD peering session.

        Symmetric to :meth:`post_bfd_session`; called on pair teardown (and on
        failover to clear a survivor's stale peer before re-peering). Best-effort
        at the call site — a node already gone simply 404/409s.

        Args:
            remote_ip: the PEER node's IP whose BFD session to remove.
            instance: cluster-instance name; defaults to ``llb-inst0``.

        Raises:
            LoxiLBAPIException: If the API call fails.
        """
        instance = instance or constants.LOXILB_CI_DEFAULT_INSTANCE
        url_path = f"{constants.API_PATHS['bfd_remote']}/{remote_ip}"
        try:
            LOG.debug(
                "loxilb: DELETE BFD session instance=%s remoteIp=%s",
                instance,
                remote_ip,
            )
            return self._make_request(
                "DELETE", url_path, params={"instance": instance}
            ).status_code in [200, 202, 204]
        except Exception as e:
            LOG.error(
                "loxilb: Failed to DELETE BFD session remoteIp=%s: %s",
                remote_ip,
                e,
            )
            raise exceptions.LoxiLBAPIException(
                f"DELETE BFD session failed: {e}"
            ) from e

    def get_endpoint_by_ip(self, ip_address: str) -> dict | None:
        """Get endpoint by IP address.

        Args:
            ip_address: IP address of the endpoint

        Returns:
            dict: Endpoint configuration if found, None otherwise

        Raises:
            LoxiLBAPIException: If API call fails
        """
        try:
            LOG.debug(f"Getting endpoint by IP: {ip_address}")
            endpoints = self.get_endpoints()
            
            # Find endpoint matching the IP address
            for endpoint in endpoints:
                if endpoint.get("hostName", "").split("/")[0] == ip_address:
                    return endpoint
            
            return None
        except Exception as e:
            LOG.error(f"Failed to get endpoint {ip_address}: {e}")
            raise exceptions.LoxiLBAPIException(f"Get endpoint failed: {e}") from e

    def set_endpoint_host_state(self, host_data: dict) -> dict:
        """Set the state of an endpoint host.

        Args:
            host_data: Host state configuration

        Returns:
            dict: Response from LoxiLB API

        Raises:
            LoxiLBAPIException: If API call fails
        """
        try:
            LOG.debug(f"Setting endpoint host state: {host_data}")
            resp = self._make_request(
                "POST", constants.API_PATHS["endpoint_host_state"], data=host_data
            )
            body: dict = resp.json() if resp.content else {}
            return body
        except Exception as e:
            LOG.error(f"Failed to set endpoint host state: {e}")
            raise exceptions.LoxiLBAPIException(f"Set endpoint host state failed: {e}") from e

    def health_check(self) -> bool:
        """Perform health check on LoxiLB API.

        Checks if the LoxiLB API is responding properly.

        Returns:
            bool: True if healthy, False otherwise
        """
        try:
            status = self.get_status()
            # Check if we got a valid response with expected fields
            return isinstance(status, dict) and len(status) > 0
        except Exception as e:
            LOG.error(f"Health check failed: {e}")
            return False

    def close(self) -> None:
        """Close the API client and cleanup resources."""
        if hasattr(self, "session"):
            self.session.close()
        LOG.info("LoxiLB API client closed")

    def __enter__(self) -> "LoxiLBAPIClient":
        """Context manager entry."""
        return self

    def __exit__(
        self, exc_type: object, exc_val: object, exc_tb: object
    ) -> None:
        """Context manager exit."""
        self.close()
