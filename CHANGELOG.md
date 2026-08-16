# Changelog

All notable changes to the LoxiLB Octavia Driver project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-08-15

First release since 1.0.3 (2025-09-01). This version makes the deployment shape an
explicit, supported choice — the driver either programs an operator-managed LoxiLB
cluster or boots and manages its own LoxiLB Nova VMs, including an active/standby pair
with automatic failover. Status reporting moves onto the Octavia driver-agent contract,
the Octavia↔LoxiLB resource mapping moves from a JSON file into the Octavia database,
and the support matrix is re-based on OpenStack 2025.1 Epoxy / 2025.2 Flamingo,
Python 3.10–3.12 and `octavia-lib >= 3.8.0`. It also carries a large volume of
correctness work found by driving the driver end-to-end with `octavia-tempest-plugin`
against live DevStack clouds.

### Added

- **Two deployment topologies, selected by `[loxilb] deployment_topology`.** `external`
  (the default) programs an operator-managed LoxiLB cluster reachable at
  `[loxilb] api_endpoints`; `amphora_style` boots and manages a dedicated LoxiLB Nova VM
  per load balancer. The choice is resolved once at controller-worker start and selects a
  backend strategy that owns create, failover, teardown and heartbeat. See the
  external-mode deployment guide, kept in the development repository.
- **Active/standby high availability for driver-managed LoxiLB.** A two-VM pair placed
  through a Nova server group, peered over BFD after boot, with the VIP pinned on the
  elected master only and moved on failover. `openstack loadbalancer failover` dispatches
  to a pair failover for an active/standby load balancer and to a VM rebuild with
  database replay for a single one, and a config-gated auto-heal rebuilds only the failed
  node so the survivor keeps serving. Tunable through `[loxilb] auto_heal_enabled`,
  `auto_heal_bfd_timeout`, `ha_mode`, `bfd_interval`, `bfd_retry`, `bfd_peer_network`,
  `preempt`, `preempt_delay`, `bfd_master_reboot_attempts` and `anti_affinity_policy`
  (defaulting to `soft-anti-affinity` so an all-in-one cloud can still boot a pair).
- **Per-load-balancer topology through Octavia flavors** — a new `loadbalancer_topology`
  flavor key (`SINGLE` or `ACTIVE_STANDBY`), so single and HA load balancers can coexist
  on one cloud instead of the cloud-wide `[loxilb] default_topology` applying to all of
  them.
- **VIP networking mode `[loxilb] vip_mode`** — `l2_aap` (default; the driver plumbs the
  VIP through Neutron allowed-address-pairs) or `bgp` (LoxiLB advertises the VIP).
  Overridable per load balancer through the `vip_mode` flavor key, which the driver
  advertises through `/lbaas/providers/loxilb/flavor_capabilities`.
- **Resource mapping is stored in the Octavia database.** Three tables
  (`loxilb_resource_mapping`, `loxilb_member_mapping`, `loxilb_lb_lock`) managed by
  Alembic migrations and applied with the new `octavia-loxilb-db-manage` console script
  (`upgrade`, `downgrade`, `current`, `history`). The controller worker verifies the
  schema is at head during start-up and refuses to run against an older one, so a missed
  migration fails fast instead of corrupting state. Mutating operations take a
  per-load-balancer lock, so concurrent sub-resource operations on the same load balancer
  no longer interleave.
- **Opt-in import of an existing JSON mapping file.** Set
  `[loxilb] migrate_legacy_mappings = true` and restart the controller worker once to
  import `/var/lib/octavia/loxilb_id_mappings.json` into the database; the file is
  renamed on success and later restarts no-op.
- **Status is reported through the Octavia driver-agent contract** instead of being
  written to the Octavia database by the driver, plus a heartbeat service
  (`[loxilb] heartbeat_interval`, default 30 s, constrained below 60 s so
  octavia-health-manager does not flip load balancers to `ERROR`) that refreshes load
  balancer and member operating status between requests.
- **LoxiLB version discovery and per-version capability adapters.** The client reads
  `GET /version` on connect and routes to the matching adapter; `[loxilb] api_version`
  pins it explicitly. An unsupported value fails closed with `UnsupportedOptionError`
  rather than silently falling back.
- **Public LoxiLB builds are accepted out of the box.** Version discovery recognises the
  strings a public LoxiLB actually reports (`0.9.8.8`, `0.9.8.6-beta`, `0.9.8-dev`) and
  routes them to an OSS capability adapter derived from the public API specification, so
  a driver pointed at `ghcr.io/loxilb-io/loxilb` works with `[loxilb] api_version` unset.
  Earlier versions recognised only enterprise version strings and refused a public build
  unless the operator pinned `api_version` by hand.
- **The published API specification is vendored, so no private repository is needed to
  build.** `3rdparty/loxilb/api/swagger.yml` is committed from the upstream
  `loxilb-io/loxilb` release tag recorded in `.loxilb-version`, with attribution in
  `3rdparty/loxilb/README.md` and `NOTICE`, and the generated client is regenerated from
  it. A clean checkout builds and passes its offline test suite with no access to any
  non-public repository. Note that `.loxilb-version` pins the *code-generation input*; it
  is a separate axis from the runtime version allowlist above.
- **A typed intent schema and explicit translators.** Every Octavia resource is
  normalised into a strict pydantic model before translation, with separate
  Octavia→LoxiLB and LoxiLB→Octavia translators, so heterogeneous inputs (octavia-lib
  provider objects and Octavia server data models) are validated at one boundary.
- **An up-front unsupported-option gate.** Intents LoxiLB cannot honour now raise
  `UnsupportedOptionError` at create/update instead of being accepted and silently
  mistranslated: `HTTP_COOKIE` / `APP_COOKIE` session persistence, multi-valued
  health-monitor `expected_codes`, listener `insert_headers`, L7 policies,
  `TERMINATED_HTTPS` with a TLS container reference, a per-listener `connection_limit`
  other than `-1`, and `TLS-HELLO` health monitors. Member `backup` and a
  `monitor_address` differing from the member address are gated on what the connected
  LoxiLB version reports it supports.
- **Per-member health probes.** Attaching a health monitor now programs a real LoxiLB
  endpoint probe for each member — honouring a per-member `monitor_port` — and feeds the
  probe result back as that member's `operating_status`.
- **Weighted round robin.** A `ROUND_ROBIN` pool with non-uniform member weights maps to
  LoxiLB's priority selector instead of being flattened to plain round robin; uniform
  weights still map to plain round robin.
- **`max_retries_down` is honoured**, driving LoxiLB's endpoint down-counter from both
  health-monitor probe paths.
- **`admin_state_up = false` at create is supported.** The load balancer is provisioned,
  reports `OFFLINE`, and no LoxiLB rule is programmed until it is enabled.
- **Cross-tenant VIP collision detection runs on the external create path**, rejecting a
  VIP already claimed on the shared LoxiLB cluster before any CRUD work starts.
- **An `oslo.config.opts` entry point**, so `oslo-config-generator` can emit the
  `[loxilb]` option reference directly from the installed package.
- **Continuous integration.** Unit tests on Python 3.10, 3.11 and 3.12; a hard mypy +
  bandit quality gate; a pinned `ruff` lint gate; and a manually dispatched AWS testbed
  workflow that runs `octavia-tempest-plugin` against the driver on a live DevStack
  cloud. 1.0.3 had no CI workflows at all.
- **Operator documentation** — [docs/INSTALL.md](docs/INSTALL.md) and
  [docs/LOXILB-VM-IMAGES.md](docs/LOXILB-VM-IMAGES.md), plus the maintainer release
  runbook, the external-mode deployment guide, the release capability matrix, the
  LoxiLB gap register and the benchmark comparison, all of which are kept in the
  development repository.

### Changed

- **Python 3.10 – 3.12** (`requires-python = ">=3.10,<3.13"`). Python 3.8 and 3.9 are no
  longer supported.
- **`octavia-lib >= 3.8.0`** (was `>= 2.5.0`), required for the driver-agent status-push
  contract.
- **Targets OpenStack 2025.1 Epoxy and 2025.2 Flamingo.**
- **All runtime dependencies are declared in `pyproject.toml`.** 1.0.3 declared seven
  while the driver actually imported `oslo.messaging`, `oslo.db`, `oslo.concurrency`,
  `oslo.serialization`, `oslo.reports`, `taskflow`, `cotyledon`, `SQLAlchemy`, `alembic`,
  `stevedore` and more; a plain `pip install octavia-loxilb-driver` produced an install
  that crashed on import. Every runtime dependency is now declared in one place.
- **The advertised flavor and availability-zone capability keys changed.** The supported
  flavor keys are now `vip_mode` and `loadbalancer_topology` (1.0.3 advertised `topology`,
  `compute_flavor`, `enable_anti_affinity` and `performance_tier`); the availability-zone
  keys are now `compute_zone`, `management_network` and `valid_vip_networks` (1.0.3
  advertised `availability_zone` and `enable_cross_zone_load_balancing`). Any other key
  in a flavor profile is now rejected at validation.
- **Load balancer provisioning no longer runs inside `octavia-api`.** The API-side driver
  validates and normalises the request and hands it to the controller worker, so an
  `openstack loadbalancer create` no longer blocks an API worker for the duration of a
  Nova VM boot.
- **One version source.** `octavia_loxilb_driver/version.py` is authoritative; the
  hard-coded duplicate version strings in `setup.py` and `common/constants.py` are gone.
- **Repository URLs point at `github.com/loxilb-io/octavia-loxilb-driver`.**
- **The build backend requires `setuptools >= 64`** for PEP 660 editable installs
  (`pip install -e .`); `setuptools_scm` is no longer used, and tests are excluded from
  the wheel and sdist.
- **`[loxilb] id_mapping_storage_path` is deprecated** — retained only as the source path
  for the opt-in JSON-to-database import, and slated for removal in a later v1.x release.
- **Developer tooling:** `ruff` and `ruff format` replace black, isort, flake8 and
  pylint; mypy enforces full annotations on the `driver/` and `api/` surface and
  type-checks the rest; bandit runs over the driver package. All three are merge gates.

### Removed

- **The `octavia-loxilb-health-check` console script**, and the module behind it.
- **The `octavia-loxilb-worker` console script**, its module, and the
  `octavia-loxilb-worker.service` unit — it duplicated
  `octavia-loxilb-controller-worker`, which is the supported worker.
- **The `octavia.driver_agent.provider_agents` entry point.** Its import path never
  resolved and its callable signature was wrong; the in-process provider driver plus the
  controller worker is the supported deployment.
- **The JSON-file resource mapper**, replaced by the database-backed store.
- **Legacy packaging** — the in-package `setup.py` and `requirements.txt` duplicates,
  and the root `requirements.txt` / `requirements-dev.txt`. `pyproject.toml` is the
  single manifest.
- **Direct Octavia-database status writes** and the notification-task path they used.
- **Dead L7 task classes and unused status-mapping tables.**

### Fixed

- **Load balancers stuck in `PENDING_CREATE`.** Status writes issued directly from the
  flow held a non-committing row lock that blocked the driver-agent status push, so a
  load balancer that had in fact been created never reached `ACTIVE`. The driver agent is
  now the sole status authority.
- **Sub-resource operations wedged in `PENDING_*`.** The RPC endpoints read the resource
  primary key from the wrong place and could not resolve the owning load balancer, so
  listener, pool, member and health-monitor operations silently never ran; deletes wedged
  in `PENDING_DELETE` the same way.
- **A listener or pool left in `PENDING_UPDATE` after a child operation**, which made the
  next request on it fail with a 409 "immutable" error. Ancestor status is now reset
  across the whole chain, and a cascade delete reports the deleted subtree.
- **`operating_status` was reported as a blanket `ONLINE`.** It is now computed per
  Octavia's rules — including `OFFLINE` for a pool with no listener — and `NO_MONITOR` is
  no longer overwritten for members without a health monitor.
- **Traffic blackholed because the VIP was never pinned inside the LoxiLB VM.** On a
  cloud with `default_topology = ACTIVE_STANDBY`, a single load balancer deferred the
  in-guest VIP pin to a master-election hook that never fires for one node, so ARP for
  the VIP was never answered. The pin now follows the per-load-balancer topology.
- **Cross-subnet traffic did not return.** The driver now plumbs the VIP-subnet NIC
  in-guest, sets the default route, and forces onearm NAT for the `l2_aap` cross-subnet
  return path.
- **Pool members were never programmed into the LoxiLB rule**, so a load balancer with a
  healthy backend still forwarded nothing.
- **Listener ports were unreachable, and the controller worker could not reach a
  driver-managed LoxiLB VM's API.** The VM's VIP-NIC security group is now opened for
  each listener port (without closing a shared group out from under sibling listeners),
  its management NIC lands on the management network with its own security group, and
  sub-resource operations are routed to that VM's endpoint rather than a fixed address.
- **`loadbalancer delete --cascade` leaked resources and could refuse to run.**
  Driver-created Neutron ports are now deleted before the VM, active/standby deletes go
  through the pair teardown so the Nova server group is removed, the health-monitor
  mapping row is swept, and a cascade delete no longer re-validates option support and
  refuses to delete a tree carrying an option the gate rejects.
- **`openstack loadbalancer create --disable` orphaned the Octavia VIP port**, which then
  blocked deletion of the tenant network.
- **MySQL connection exhaustion under sustained load** (`(1040) Too many connections`,
  followed by Nova 500s and load balancers flipping to `ERROR`). The driver opened a
  fresh OpenStack SDK connection at 22 call sites and never closed one, and leaked bare
  database sessions on the failover paths. Connections are now cached per thread and
  every session is context-managed.
- **Health monitors were accepted but did nothing** — no probe was programmed into LoxiLB
  and no per-member status was pushed — and creation outright failed on valid input:
  octavia-lib's hyphenated `UDP-CONNECT` type was rejected, a `timeout` greater than or
  equal to `delay` was rejected instead of clamped, and `max_retries` was read from a
  field the server-side model does not carry.
- **Update paths crashed or wedged** — listener and member update, the load balancer
  enable path, and validation of the merged old-plus-new intent — and a listener create
  could POST an empty rule to LoxiLB before its endpoints existed.
- **The flavor and availability-zone capability responses were nested dictionaries**,
  which `octavia-api` rejects with HTTP 400; they are now the flat
  `{name: description}` strings the provider contract requires.
- **Controller-worker start-up and teardown races.** The boot-time connectivity probe
  blocked start-up and raced the first incoming RPC, and auto-heal treated a
  `PENDING_DELETE` load balancer as a candidate for repair, fighting its teardown.
- **Flow lifecycle-task imports used Octavia's v1 path** and crashed on OpenStack 2025.1.
- **The install instructions could not be followed.** The wheel shipped no non-Python
  files, so copying the systemd unit out of `site-packages` was impossible — the unit
  file, `etc/octavia.conf.sample`, `alembic.ini` and the migration template are now
  packaged. Copy-pastable `ini` snippets in `README.md` and `docs/INSTALL.md` used
  trailing inline `#` comments, which oslo.config does not strip, so pasting one
  prevented `octavia-api` from starting; comments are now on their own lines, with a CI
  guard.

### Security

- **Fault strings attached to a status update are truncated**, so a Python traceback —
  and anything it might carry — cannot leak into the Octavia status record an API caller
  can read.
- **`[loxilb] auth_pass` is registered as a secret**, so oslo redacts it from config dumps
  and logs, and per-call authentication logging was lowered to `DEBUG`.
- **`bandit` runs over the driver package as a merge gate**, with every finding either
  fixed or explicitly dispositioned.

### Known limitations

These are LoxiLB-side gaps tracked in the LoxiLB gap register; the
validated-versus-pending status of each load balancing algorithm and traffic scenario
is tracked in the release capability matrix. Both are kept in the development
repository.

- **`LEAST_CONNECTIONS` forwards UDP only.** The driver programs the rule correctly, but
  the LoxiLB datapath does not forward TCP least-connections traffic, and HTTP and HTTPS
  ride TCP. Use `ROUND_ROBIN` or `SOURCE_IP` for TCP, HTTP and HTTPS pools that need
  balancing (GAP-LX-031).
- **No TLS termination.** `TERMINATED_HTTPS` with a Barbican certificate reference is
  rejected, as is backend re-encryption and HTTPS health-monitor certificate validation
  (GAP-LX-005, GAP-LX-011, GAP-LX-016).
- **No L7 policies or L7 rules** — path, header and cookie matching, redirects and
  rejects are all rejected up front (GAP-LX-019).
- **No `HTTP_COOKIE` or `APP_COOKIE` session persistence** (GAP-LX-010).
- **No IPv6 or dual-stack VIPs and members** (GAP-LX-014).
- **No per-listener connection limit and no HTTP header insertion** (GAP-LX-006,
  GAP-LX-026, GAP-LX-008).
- **A newly added rule or member can take minutes to begin forwarding** when the backend
  sits on a different segment from LoxiLB, because the datapath waits for a periodic host
  probe before the entry goes live (GAP-LX-029).
- **Validation status.** Real client-to-VIP traffic is gate-validated for basic TCP,
  `SOURCE_IP` over TCP/UDP/HTTP, and `LEAST_CONNECTIONS` over UDP. Round-robin traffic
  over TCP/HTTP/UDP and health-monitor-driven traffic map correctly at the control plane,
  but are not yet gate-validated end to end — they are not release claims.
- **`vip_mode = bgp` combined with `deployment_topology = external`** has a working
  configuration path but could not be validated on the AWS test fabric, which cannot host
  a BGP peer. `l2_aap` is the validated external VIP mode (GAP-LX-030).

### Upgrade notes

Upgrading in place from 1.0.x requires operator action. The full procedure is in
[docs/INSTALL.md](docs/INSTALL.md).

- **Python 3.8 and 3.9 are no longer supported.** Install into the same 3.10–3.12
  interpreter `octavia-api` runs on.
- **`octavia-lib` must be `>= 3.8.0`.** `pip` will pull it, but verify the other Octavia
  services sharing that environment still start.
- **Create the driver's database schema before starting the controller worker:**

      octavia-loxilb-db-manage --config-file /etc/octavia/octavia.conf upgrade head

  The tables are created in the Octavia database configured under `[database]`. The
  controller worker refuses to start against a schema that is not at head, so run this
  first on every upgrade.
- **Existing ID mappings are not imported automatically.** If you have a
  `/var/lib/octavia/loxilb_id_mappings.json` from 1.0.x, set
  `[loxilb] migrate_legacy_mappings = true` and restart the controller worker once;
  otherwise load balancers created under 1.0.x will have no mapping rows and their
  sub-resource operations will not resolve.
- **`octavia-loxilb-health-check` and `octavia-loxilb-worker` no longer exist.** Update
  any systemd unit, health probe or cron entry that invokes them.
  `octavia-loxilb-worker.service` is replaced by
  `octavia-loxilb-controller-worker.service`.
- **The `octavia.driver_agent.provider_agents` entry point is gone.** If `loxilb` appears
  in `[driver_agent] enabled_provider_agents` in `octavia.conf`, remove it — otherwise
  `octavia-driver-agent` will fail to load a provider agent that no longer exists.
- **Review your Octavia flavor profiles.** Only `vip_mode` and `loadbalancer_topology`
  are accepted now; a profile still carrying the 1.0.x keys (`topology`,
  `compute_flavor`, `enable_anti_affinity`, `performance_tier`) will be rejected when a
  load balancer using it is created.
- **`[loxilb] deployment_topology` defaults to `external`.** 1.0.x always booted a LoxiLB
  Nova VM per load balancer; if you depend on that, set
  `deployment_topology = amphora_style` explicitly and provide `image_id`, `flavor_id`,
  `network_id` and `security_group_ids`.
- **This release supersedes 1.0.3 on PyPI** (`pip install --upgrade
  octavia-loxilb-driver`). Restart `octavia-api`, `octavia-driver-agent` and
  `octavia-loxilb-controller-worker` after upgrading.

## [1.0.x] - 2025-09-01

*Changes accumulated between 1.0.0 and 1.0.3. The original entry was filed as
"Unreleased" and did not record which patch release shipped each item.*

### Added
- Comprehensive documentation structure with organized sections
- ID mapping system with persistent storage and recovery capabilities
- Health monitoring coordination between member and health monitor drivers
- State reconciliation mechanisms for robust operation
- Cross-driver coordination to prevent orphaned resources
- Deterministic ID generation for recovery scenarios
- Comprehensive test suite with 121+ passing tests
- Configuration validation and testing tools
- Debug mode with detailed logging and API tracing
- Performance optimization and connection pooling
- Security enhancements with input validation and SSL support

### Changed
- Refactored documentation from 33+ scattered files to organized structure
- Improved test base class to prevent duplicate configuration registration
- Enhanced error handling with specific exception types
- Optimized API client with retry logic and rate limiting
- Streamlined driver architecture with better separation of concerns

### Fixed
- DuplicateOptError in test suite due to repeated config registration
- AttributeError in health monitor coordination tests
- Orphaned health monitoring resources when members are deleted
- Missing ID mappings during runtime operations
- State inconsistencies between Octavia and LoxiLB

### Removed
- Redundant and outdated documentation files
- Unused imports and obsolete code comments
- Temporary development files and work-in-progress documentation

## [1.0.0] - 2023-12-01

### Added
- Initial release of LoxiLB Octavia Driver
- Core provider driver implementation
- LoadBalancer, Listener, Pool, Member, and HealthMonitor drivers
- LoxiLB API client with REST API integration
- Resource mapping between Octavia and LoxiLB resources
- Basic error handling and logging
- Unit and functional test framework
- OpenStack Octavia provider driver interface implementation
- DevStack integration for development environment
- Docker containerization support
- Basic documentation and setup guides

### Features
- **Load Balancer Management**: Create, update, delete, and list load balancers
- **Multi-Protocol Support**: HTTP, HTTPS, TCP, and UDP load balancing
- **Health Monitoring**: HTTP and TCP health checks with configurable parameters
- **Load Balancing Algorithms**: Round-robin, least connections, and weighted algorithms
- **SSL Termination**: HTTPS offloading and certificate management
- **Member Management**: Dynamic addition and removal of backend servers
- **High Availability**: Multi-instance deployment support
- **OpenStack Integration**: Full compatibility with Octavia service

### Technical Specifications
- **Python Version**: 3.8+
- **OpenStack Compatibility**: Victoria, Wallaby, Xena, Yoga
- **LoxiLB API Version**: v1
- **Database**: SQLite for development, MySQL/PostgreSQL for production
- **Message Queue**: RabbitMQ or Apache Kafka
- **Authentication**: OpenStack Keystone integration

### Dependencies
- octavia >= 8.0.0
- requests >= 2.25.0
- oslo.config >= 8.0.0
- oslo.log >= 4.0.0
- oslo.utils >= 4.0.0
- stevedore >= 3.0.0

### Configuration
- LoxiLB API endpoint configuration
- Authentication and security settings
- Timeout and retry parameters
- Logging and debugging options
- Health monitoring configuration
- Resource quotas and limits

### Testing
- Unit tests with mock LoxiLB API
- Functional tests with real LoxiLB instance
- Integration tests with OpenStack DevStack
- Performance and load testing capabilities
- Continuous integration with GitHub Actions

### Documentation
- Installation and configuration guides
- API documentation and examples
- Architecture and design documentation
- Troubleshooting and FAQ
- Developer contribution guidelines

### Known Limitations
- Single LoxiLB backend per driver instance
- Limited to IPv4 addressing
- No support for L7 routing rules
- Basic SSL certificate management

### Migration Notes
- New installation only (no migration from other drivers)
- Requires LoxiLB v1.0+ for full feature compatibility
- OpenStack Octavia v8.0+ required for provider driver support

### Security Considerations
- Secure API communication with LoxiLB
- Input validation and sanitization
- Authentication and authorization
- Network security and isolation
- Audit logging and monitoring

### Performance Characteristics
- Supports up to 1000 load balancers per driver instance
- Sub-second response times for most operations
- Horizontal scaling through multiple driver instances
- Efficient resource utilization and memory management

### Backwards Compatibility
- No backwards compatibility (initial release)
- Future versions will maintain API stability
- Configuration format may change between major versions

### Support
- Community support through GitHub issues
- Documentation and examples provided
- Commercial support available separately
- Regular updates and security patches

---

## Development History

### Pre-1.0.0 Development

#### Phase 1: Initial Development (2023-06-01 to 2023-08-31)
- Basic driver framework implementation
- LoxiLB API client development
- Core resource drivers (LoadBalancer, Listener, Pool)
- Initial testing framework

#### Phase 2: Feature Expansion (2023-09-01 to 2023-10-31)
- Member and HealthMonitor drivers
- Enhanced error handling
- Configuration management
- DevStack integration

#### Phase 3: Production Readiness (2023-11-01 to 2023-11-30)
- Comprehensive testing
- Documentation completion
- Performance optimization
- Security hardening
- Release preparation

### Recent Development Focus

#### Codebase Refinement (2023-12-01 to Present)
- Test suite enhancement and debugging
- ID mapping system implementation
- Health monitor coordination
- Documentation restructuring
- State reconciliation mechanisms
- Performance improvements
- Security enhancements

---

## Contribution Guidelines

### Versioning Policy
- **Major Version**: Breaking changes, major feature additions
- **Minor Version**: New features, backwards compatible
- **Patch Version**: Bug fixes, security updates

### Release Schedule
- Major releases: Annually
- Minor releases: Quarterly
- Patch releases: As needed for critical issues

### Change Documentation
- All changes must be documented in this changelog
- Breaking changes must be clearly marked
- Migration guides provided for major changes
- Security updates highlighted with severity level

### Quality Assurance
- All changes require test coverage
- Performance impact must be evaluated
- Security review for relevant changes
- Documentation updates required

For detailed development information, see [CONTRIBUTING.md](CONTRIBUTING.md).
For capability and compatibility changes across releases, see the release capability
matrix, which is kept in the development repository.
