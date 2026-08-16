#!/usr/bin/env python

# Copyright 2025 LoxiLB
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

import sys
import threading

import cotyledon
from cotyledon import oslo_config_glue
from octavia.common import service as octavia_service
from oslo_config import cfg
from oslo_db.sqlalchemy import enginefacade
from oslo_log import log as logging
from oslo_reports import guru_meditation_report as gmr
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver import version
from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import config as loxilb_config
from octavia_loxilb_driver.common import heartbeat_service
from octavia_loxilb_driver.controller.queue import consumer
from octavia_loxilb_driver.db import check as db_check
from octavia_loxilb_driver.db import migrator as db_migrator
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.strategy import (
    AmphoraStyleStrategy,
    ExternalClusterStrategy,
)

CONF = cfg.CONF
LOG = logging.getLogger(__name__)

# D-55: Mapping from CONF.loxilb.deployment_topology value → BackendStrategy class.
# T-03-04b-01 mitigation: oslo.config StrOpt(choices=...) rejects anything not in
# ['external', 'amphora_style'] at config-load time.  This dict is a defensive
# second layer — a KeyError here produces a clear LOG.error + sys.exit before any
# worker is spawned.
_STRATEGIES = {
    "external": ExternalClusterStrategy,
    "amphora_style": AmphoraStyleStrategy,
}


def _run_boot_connectivity_probe(api_client):
    """W-3 boot connectivity probe body (runs in a daemon thread).

    Strictly non-fatal: a failing or slow ``health_check()`` must NEVER block or
    abort boot.  Some deployments legitimately start the controller-worker before
    the LoxiLB cluster is reachable; the Phase 4 RUNTIME-09 reconciler closes the
    eventual-consistency gap once the cluster comes online.

    The "verified" INFO line MUST only print on a genuine success.  Note
    ``LoxiLBAPIClient.health_check()`` returns a ``bool`` (False on failure) and
    does NOT raise on an unreachable cluster, so success has to be gated on the
    RETURN VALUE — a bare ``try`` would log "verified" even against a dead
    endpoint (the misleading-log bug fixed by quick 260611-gjx, caught live on
    a fresh box where localhost:11111 was unreachable yet "verified" printed).
    """
    try:
        healthy = api_client.health_check()
    except Exception as exc:
        LOG.warning(
            "loxilb: initial connectivity probe raised at controller-worker "
            "boot (%s) — worker continuing; retries via per-call tenacity",
            exc,
        )
        return

    if healthy:
        LOG.info(
            "loxilb: initial LoxiLB cluster connectivity verified at "
            "controller-worker boot"
        )
    else:
        LOG.warning(
            "loxilb: initial connectivity probe reported LoxiLB unreachable at "
            "controller-worker boot — worker continuing; retries via per-call "
            "tenacity"
        )


def _spawn_boot_connectivity_probe(api_client):
    """Start the W-3 connectivity probe in a daemon thread and return it.

    Returning a daemon thread (never joined) is what unblocks the cold-start RPC
    consumer race (STATE.md RUN 2 root cause): ``main()`` falls straight through
    to construct + run ``cotyledon.ServiceManager()`` so the RPC ConsumerService
    binds the ``loxilb_octavia`` queue in ~1-2s instead of waiting ~26s on a
    ``health_check()`` that retries an unreachable static ``localhost:11111``.
    """
    probe = threading.Thread(
        target=_run_boot_connectivity_probe,
        args=(api_client,),
        name="loxilb-boot-probe",
        daemon=True,
    )
    probe.start()
    return probe


def main():
    """Main entry point for starting the LoxiLB controller worker."""
    # Use Octavia's service preparation function
    octavia_service.prepare_service(sys.argv)

    # Register LoxiLB configuration options
    loxilb_config.register_opts(CONF)

    # Set up logging
    LOG.info("Starting LoxiLB controller worker...")
    LOG.debug('Full set of CONF:')
    CONF.log_opt_values(LOG, logging.DEBUG)

    # Set up guru meditation report
    gmr.TextGuruMeditation.setup_autorun(version)

    # --- Phase 2 Plan 02-04: schema-head verification before workers start.
    # Runs in main() BEFORE sm.run() so MigrationRequiredError surfaces as
    # a clean systemd "Service entered failed state" rather than a cotyledon
    # restart loop (RESEARCH Pattern 5 Open Question 4, Assumption A7).
    # Plan 02-05 inserts the migrator hook IMMEDIATELY AFTER this block.
    #
    # CRITICAL (live-confirmed c5.metal 2026-06-01): use a LOCAL
    # enginefacade.transaction_context() for the driver's own ResourceMappingStore
    # engine — NOT the GLOBAL enginefacade.writer. The worker also queries the
    # Octavia DB via octavia.db.api.get_session(), which lazily calls
    # enginefacade.configure() on the GLOBAL facade the first time an RPC is
    # handled. If we start the global facade here (enginefacade.writer.get_engine()),
    # that later configure() raises AlreadyStartedError and EVERY worker DB lookup
    # fails (NoResultFound -> create_load_balancer never finds the LB row). A local
    # transaction_context owns the driver's engine and leaves the global facade
    # untouched for octavia.db.api.
    _loxilb_db_ctx = enginefacade.transaction_context()
    _loxilb_db_ctx.configure(connection=CONF.database.connection)
    engine = _loxilb_db_ctx.writer.get_engine()
    db_check.assert_schema_at_head(engine)
    # --- End Phase 2 Plan 02-04 insertion

    # --- Phase 2 Plan 02-05: opt-in legacy JSON -> DB migration.
    # Runs AFTER assert_schema_at_head (DB known to be at head) and BEFORE
    # sm.run() (MigrationError surfaces as a clean systemd failure).
    # Gated by [loxilb] migrate_legacy_mappings (default False) per D-45.
    #
    # Plan 02-06 (CR-01) gap-closure: build a proper SQLAlchemy sessionmaker
    # bound to the oslo.db engine instead of passing enginefacade.writer.using
    # (which has signature (context) -> ContextManager and cannot be invoked
    # as a zero-arg factory by ResourceMappingStore). expire_on_commit=False
    # keeps loaded attributes valid after commit so callers can safely read
    # row state inside the with_lb_locked context window.
    _session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    store = ResourceMappingStore(session_factory=_session_factory)
    db_migrator.migrate_legacy_json_if_present(store)
    # --- End Phase 2 Plan 02-05 insertion

    # --- Phase 3 Plan 03-04b Step 1: D-55 BackendStrategy boot selection.
    # Instantiate the API client once; it is shared by the strategy and by the
    # boot-time connectivity probe (W-3).
    api_client = LoxiLBAPIClient(CONF.loxilb)

    # Defensive guard: deployment_topology should already be validated by
    # oslo.config StrOpt(choices=...), but guard against future cfg drift.
    deployment_topology = CONF.loxilb.deployment_topology
    if deployment_topology not in _STRATEGIES:
        LOG.error(
            "loxilb: invalid deployment_topology '%s'; valid choices: %s. "
            "Controller worker cannot start.",
            deployment_topology,
            list(_STRATEGIES.keys()),
        )
        sys.exit(1)

    strategy_cls = _STRATEGIES[deployment_topology]
    strategy = strategy_cls(
        api_client=api_client,
        resource_mapper=store,
        config=CONF.loxilb,
    )
    LOG.info(
        "loxilb: selected BackendStrategy '%s' for deployment_topology='%s'",
        strategy_cls.__name__,
        deployment_topology,
    )
    # --- End D-55 strategy block

    # --- Phase 3 Plan 03-04b Step 6: W-3 connectivity probe relocation.
    # The initial LoxiLB connectivity probe has been MOVED here from
    # LoxiLBProviderDriver.__init__ (which runs inside the synchronous
    # octavia-api process and must not perform blocking I/O beyond
    # translation + cast per the CONTEXT boundary).
    # W-3 fix: logs WARNING on failure — does NOT fail boot.  Some deployments
    # legitimately start the controller-worker before the LoxiLB cluster is
    # reachable; Phase 4 RUNTIME-09 reconciler closes the eventual-consistency
    # gap once the cluster comes online.
    #
    # COLD-START RACE FIX (quick 260611-gjx, live-proven on a fresh box): the
    # probe now runs in a DAEMON THREAD and main() does NOT join it.  The old
    # inline health_check() spent ~26s in tenacity retries against an
    # unreachable static localhost:11111 on a fresh box, so cotyledon's RPC
    # ConsumerService bound the loxilb_octavia queue ~26-30s late.  A
    # create_load_balancer cast that landed in that window hit the topic
    # exchange with no bound queue and was silently discarded by RabbitMQ → LB
    # wedged at PENDING_CREATE.  Threading the probe lets the ConsumerService
    # bind in ~1-2s regardless of LoxiLB reachability.
    _spawn_boot_connectivity_probe(api_client)
    # --- End W-3 connectivity probe

    # Create and run the service manager with cotyledon.
    # strategy is threaded through args → ConsumerService → Endpoints →
    # LoxiLBControllerWorker (D-55 full thread per Step 2).
    sm = cotyledon.ServiceManager()
    sm.add(consumer.ConsumerService,
           workers=CONF.loxilb.worker_threads,
           args=(CONF, strategy))
    # D-10 / RUNTIME-09: single-worker heartbeat service pushes operating_status
    # every heartbeat_interval seconds (default 30, max 59 — always < 60 so
    # octavia-health-manager never flips LBs to ERROR).
    # `store` is in scope from line 91 (confirmed B4 fix).
    sm.add(
        heartbeat_service.HeartbeatService,
        workers=1,
        args=(CONF, strategy, store),
    )

    # Set up configuration reloading
    oslo_config_glue.setup(sm, CONF, reload_method="mutate")

    LOG.info("LoxiLB controller worker starting with %d workers",
             CONF.loxilb.worker_threads)

    # Run the service manager
    sm.run()


if __name__ == '__main__':
    main()
