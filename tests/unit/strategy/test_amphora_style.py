# tests/unit/strategy/test_amphora_style.py
"""Contract guards for ``octavia_loxilb_driver.strategy.amphora_style`` (D-56).

``AmphoraStyleStrategy`` was a Phase-4 placeholder (every lifecycle method raised
the not-implemented placeholder) but was FULLY IMPLEMENTED in Phase 9 — the
module now raises no such placeholder. These tests therefore lock the CURRENT
contract: the strategy is wired and each lifecycle method DISPATCHES (builds/runs
its provisioning flow, probes health, or drives failover) rather than raising the
removed placeholder.

The bare unit env (octavia-lib only, no octavia-server) is closed by the sibling
``conftest.py`` (registers the [loxilb]/config_file oslo opts + stubs
``octavia.api.drivers.utils``). Collaborators are mocked so no real
Nova/Neutron/DB/network call happens; the assertions verify dispatch, not the
downstream side effects (a full amphora_style suite is out of scope here).
"""

from __future__ import annotations

import sys
from unittest import mock


def test_amphora_style_strategy_imports() -> None:
    """``strategy.amphora_style`` must be importable (Phase-9 wired)."""
    from octavia_loxilb_driver.strategy.amphora_style import (
        AmphoraStyleStrategy,  # noqa: F401
    )


def _make_strategy():
    from octavia_loxilb_driver.strategy.amphora_style import AmphoraStyleStrategy

    return AmphoraStyleStrategy(
        api_client=mock.MagicMock(),
        resource_mapper=mock.MagicMock(),
        config=mock.MagicMock(),
    )


def _fake_base_taskflow():
    """A stub for the lazily-imported ``octavia.common.base_taskflow``.

    ``bootstrap``/``teardown`` do ``from octavia.common import base_taskflow``
    then ``base_taskflow.BaseTaskFlowEngine().taskflow_load(flow, store=...)`` and
    call ``.run()``. Returns ``(module, engine_mock)`` so a test can assert the
    flow was loaded and run (dispatched) without executing any real task.
    """
    engine = mock.MagicMock(name="engine")
    btf = mock.MagicMock(name="base_taskflow")
    btf.BaseTaskFlowEngine.return_value.taskflow_load.return_value = engine
    module = mock.MagicMock(name="octavia.common.base_taskflow")
    module.base_taskflow = btf
    return module, btf, engine


def test_amphora_style_bootstrap_dispatches_flow() -> None:
    """bootstrap builds+runs the provisioning flow (Phase-9), not a placeholder."""
    strategy = _make_strategy()
    intent = mock.MagicMock()
    intent.id = "lb-001"

    module, btf, engine = _fake_base_taskflow()
    with mock.patch(
        "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
    ), mock.patch.dict(
        sys.modules,
        {"octavia.common": module, "octavia.common.base_taskflow": btf},
    ):
        # image_id set on the (MagicMock) config short-circuits image lookup.
        strategy._config.image_id = "img-1"
        strategy._config.vip_mode = "bgp"  # skip the AAP plug task
        strategy.bootstrap(intent)  # must dispatch, not raise the placeholder

    # Dispatched: the taskflow engine was loaded and run.
    assert btf.BaseTaskFlowEngine.return_value.taskflow_load.called
    assert engine.run.called


def test_amphora_style_teardown_dispatches_and_is_best_effort() -> None:
    """teardown runs its delete flow and returns (best-effort, no raise)."""
    strategy = _make_strategy()
    intent = mock.MagicMock()
    intent.id = "lb-001"

    module, btf, engine = _fake_base_taskflow()
    with mock.patch.dict(
        sys.modules,
        {"octavia.common": module, "octavia.common.base_taskflow": btf},
    ):
        result = strategy.teardown(intent, cascade=False)

    # Best-effort semantics (amphora_style.py:338): returns None, never raises.
    assert result is None
    assert engine.run.called


def test_amphora_style_failover_dispatches_teardown_and_bootstrap() -> None:
    """failover drives teardown->bootstrap (Phase-9), not a placeholder raise."""
    strategy = _make_strategy()

    # The conftest stubs octavia.api.drivers.utils; stub the octavia.db imports
    # failover also does (server-only, not a driver dep) so the DB-load path is
    # deterministic and returns a found LB.
    db_api = mock.MagicMock(name="octavia.db.api")
    db_repo = mock.MagicMock(name="octavia.db.repositories")
    session_cm = db_api.get_session.return_value
    session_cm.__enter__.return_value = mock.MagicMock(name="session")
    db_repo.LoadBalancerRepository.return_value.get.return_value = mock.MagicMock(
        name="orm_lb"
    )

    # Step 3 (DB-replay) constructs a real LoxiLBAPIClient via
    # loxilb_tasks._vm_api_client → real HTTP. Stub it: the dispatch we assert
    # (Step 1 teardown + Step 2 bootstrap) precedes the replay, and the replay is
    # out of scope for this contract guard (no real network in a unit test).
    tasks_stub = mock.MagicMock(name="loxilb_tasks")

    # from_octavia returns the replay intent; give it an empty listener list so
    # the Step-3 DB-replay loop is a clean no-op (no children to restore).
    intent = mock.MagicMock(name="intent")
    intent.listeners = []

    with mock.patch(
        "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
    ) as sdk, mock.patch(
        "octavia_loxilb_driver.strategy.amphora_style.status_pusher"
    ), mock.patch(
        "octavia_loxilb_driver.schema.octavia_intent.load_balancer.LoadBalancer.from_octavia",
        return_value=intent,
    ), mock.patch.object(
        strategy, "teardown"
    ) as teardown, mock.patch.object(
        strategy, "bootstrap"
    ) as bootstrap, mock.patch.dict(
        sys.modules,
        {
            "octavia.db": mock.MagicMock(),
            "octavia.db.api": db_api,
            "octavia.db.repositories": db_repo,
            "octavia_loxilb_driver.controller.worker.tasks.loxilb_tasks": tasks_stub,
        },
    ):
        # A live old VM so Step 1 teardown fires; bootstrap always runs (Step 2).
        sdk.get_loxilb_server_by_lb_id.return_value = mock.MagicMock(name="old_vm")
        # db_loadbalancer_to_provider_loadbalancer (conftest-stubbed) → provider_lb
        # is a MagicMock; give its .listeners an empty list too for the replay loop.
        strategy.failover("lb-001")  # must dispatch, not raise the placeholder

    # Dispatched: failover drove both the teardown (Step 1) and bootstrap (Step 2).
    assert teardown.called
    assert bootstrap.called


def test_amphora_style_heartbeat_returns_operating_status_string() -> None:
    """heartbeat probes the VM and RETURNS an operating_status str (RUNTIME-09)."""
    from octavia_lib.common import constants as lib_consts

    strategy = _make_strategy()
    intent = mock.MagicMock()
    intent.id = "lb-001"

    with mock.patch(
        "octavia_loxilb_driver.strategy.amphora_style.openstack_sdk_utils"
    ) as sdk, mock.patch(
        "octavia_loxilb_driver.strategy.amphora_style.LoxiLBAPIClient"
    ) as client_cls:
        sdk.get_loxilb_server_ip.return_value = "10.0.0.9"
        client_cls.return_value.health_check.return_value = True

        result = strategy.heartbeat(intent)  # must return a status, not raise

    assert isinstance(result, str)
    assert result in (lib_consts.ONLINE, lib_consts.OFFLINE)
    assert result == lib_consts.ONLINE
