# Quarantine: Private-Octavia Imports

**GENERATED. Do not edit by hand.** Source: `pyproject.toml`.
Regenerate: `make quarantine-doc`.

Quarantine is enforced by ruff TID251 (`[tool.ruff.lint.flake8-tidy-imports.banned-api]`).
The lint gate is a CI hard-fail. Adding a new private-octavia import requires:
1. An entry in `[tool.ruff.lint.per-file-ignores]`
2. A matching entry in `[tool.quarantine.entries]` with all five fields below.

## Import quarantine (ruff-enforced)

| File | Symbol | Replacement Plan | Target Phase | Owner |
|------|--------|------------------|--------------|-------|
| `octavia_loxilb_driver/cmd/db_manage.py` | `octavia.common.service.prepare_service` | Replace with direct oslo_config + oslo_log init | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/cmd/loxilb_controller_worker.py` | `octavia.common.service.prepare_service` | Replace with direct oslo_config + oslo_log + oslo_reports init | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/common/config.py` | `octavia.common.constants` | Vendor stable string constants into octavia_loxilb_driver.common.constants | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/common/heartbeat_service.py` | `octavia.db.api + octavia.db.repositories` | Replace octavia.db with ResourceMappingStore from Phase 2 MAP-01/02 | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/controller_worker.py` | `octavia.common.base_taskflow.BaseTaskFlowEngine + octavia.db.repositories + octavia.db.api` | Own taskflow wrapper (Phase 3); replace octavia.db with ResourceMappingStore from Phase 2 MAP-01/02 (cross-cutting: Phase 3 for taskflow, Phase 2 for DB) | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/queue/consumer.py` | `octavia.common.rpc + octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT` | Thin RPC wrapper over oslo_messaging in octavia_loxilb_driver.common.rpc; vendor RPC_NAMESPACE constant | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/queue/endpoints.py` | `octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT` | Vendor constant into octavia_loxilb_driver.common.constants | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/flow_utils.py` | `octavia.controller.worker.v2.flows.* + octavia.api.drivers.utils.provider_utils` | Own flow factories under _loxilb_api + BackendStrategy (ARCH-01/02) | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/healthmonitor_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | Reimplement the 1-2 lifecycle hooks we actually use | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/l7policy_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | L7 path additionally raises UnsupportedOptionError (CONTRACT-02) | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/l7rule_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | Same as l7policy_flows | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/listener_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | Same as healthmonitor_flows | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/loadbalancer_flows.py` | `octavia.common.exceptions` | Map to octavia_lib.api.drivers.exceptions or LoxiLBDriverException | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/member_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | Same as healthmonitor_flows | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/flows/pool_flows.py` | `octavia.controller.worker.v1.tasks.lifecycle_tasks` | Same as healthmonitor_flows | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/controller/worker/tasks/database_tasks.py` | `octavia.db.repositories + octavia.db.api` | Replace by ResourceMappingStore (Phase 2 MAP-01) | Phase 2 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/driver/pool_driver.py` | `octavia.db.repositories` | Replaced when MAP-01 lands (driver no longer queries DB directly) | Phase 2 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/driver/provider_driver.py` | `octavia.common.rpc + octavia.common.constants` | Thin RPC wrapper + vendor constants | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/strategy/amphora_style.py` | `octavia.common.base_taskflow + octavia.api.drivers.utils + octavia.db.api + octavia.db.repositories` | Own taskflow wrapper + flow factories (ARCH-01/02, Phase 3); replace octavia.db with ResourceMappingStore from Phase 2 MAP-01/02 | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/tests/unit/controller/test_controller_worker_session.py` | `octavia.common.config` | Test-only; register server config via a test fixture shim once controller_worker owns its config init (Phase 3) | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/tests/unit/controller/test_pool_operating_status.py` | `octavia.common.config` | Test-only; register server config via a test fixture shim once controller_worker owns its config init (Phase 3) | Phase 3 | @<TBD-driver-lead> |
| `octavia_loxilb_driver/tests/unit/controller/worker/flows/test_listener_sg_wiring.py` | `octavia.common.config` | Test-only; register server config via a test fixture shim once controller_worker owns its config init (Phase 3) | Phase 3 | @<TBD-driver-lead> |
| `scripts/pkg-contract-complete.py` | `octavia` | Packaging-contract gate script (not shipped code); drops the private-octavia probe when the driver no longer imports octavia-server | Phase 3 | @<TBD-driver-lead> |


## Non-import quarantine (doc-only)

These items are NOT Python imports — they are entry-point / runtime-coupling
items tracked for Phase 1 (CONTRACT-12 deletion) or Phase 3 (DriverLibrary
replacement per RUNTIME-01/07/12). They have no `[tool.ruff.lint.per-file-ignores]`
counterpart because ruff cannot enforce them.

| Identifier | Symbol | Replacement Plan | Target Phase | Action | Owner |
|------------|--------|------------------|--------------|--------|-------|
| `entrypoint:driver_agent.loxilb.deleted` | `pyproject.toml [project.entry-points] octavia.driver_agent (deleted)` | DELETED by Plan 06 - entry point was doubly broken (import path did not resolve, callable signature wrong). See analysis/02-RUNTIME-TOPOLOGY.md F3. v1 needs no provider_agent - the in-process provider driver is sufficient. | Phase 1 | DELETE | @<TBD-driver-lead> |
| `runtime:octavia.common.base_taskflow` | `octavia.common.base_taskflow.BaseTaskFlowEngine` | REPLACE WITH driver-owned taskflow engine wrapper per RUNTIME-12 (controller_worker.py:7 today). Removes the last private-octavia subclass. | Phase 3 | REPLACE WITH DRIVERLIBRARY | @<TBD-driver-lead> |
| `runtime:octavia.common.rpc` | `octavia.common.rpc.get_client / .cast - status update channel and worker cast pattern` | REPLACE WITH octavia_lib.api.drivers.driver_lib.DriverLibrary.update_loadbalancer_status over /var/run/octavia/status.sock per RUNTIME-01. Imports live at provider_driver.py:14 and similar. | Phase 3 | REPLACE WITH DRIVERLIBRARY | @<TBD-driver-lead> |
| `runtime:octavia.controller.worker.v2.flows` | `octavia.controller.worker.v2.flows.* - amphora-style flow factories` | REPLACE WITH driver-owned flow factories under controller/worker/flows/ per RUNTIME-12. Lazy-load or remove until Phase 3. | Phase 3 | REPLACE WITH DRIVERLIBRARY | @<TBD-driver-lead> |
| `runtime:octavia.db.api` | `octavia.db.api.get_session - DB session helper` | Removed when RUNTIME-07 lands (no more direct DB access from driver). | Phase 3 | REPLACE WITH DRIVERLIBRARY | @<TBD-driver-lead> |
| `runtime:octavia.db.repositories` | `octavia.db.repositories.* - Octavia DB direct queries` | REPLACE WITH DriverLibrary calls per RUNTIME-07. Driver must not query Octavia DB directly; DriverLibrary is the contracted boundary. | Phase 3 | REPLACE WITH DRIVERLIBRARY | @<TBD-driver-lead> |
