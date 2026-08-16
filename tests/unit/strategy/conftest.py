"""Env fixtures for the amphora_style strategy unit tests (14.2 §9-12).

The bare unit env installs octavia-lib only (NOT octavia-server) and does not
pre-register the [loxilb]/[DEFAULT] oslo options that the fully-implemented
``AmphoraStyleStrategy`` (Phase 9) touches transitively. These fixtures make the
amphora_style test file importable/runnable WITHOUT masking a real product
import error:

  - register the [loxilb] opt group + initialize CONF so ``CONF.config_file``
    resolves (``LoxiLBComputeCreate.__init__`` reads it via
    ``BaseLoxiLBComputeTask`` — loxilb_compute_tasks.py:33), and
  - stub ``octavia.api.drivers.utils`` (``failover`` imports it —
    amphora_style.py:1548; octavia-server is intentionally NOT a dependency,
    quarantine policy).

Deliberately NARROW: this stubs ONLY the ``octavia.api.*`` server namespace that
is genuinely absent. It does NOT stub ``octavia_lib`` (installed — stubbing it
would hide real errors) and does NOT blanket-stub ``octavia.*`` beyond the
documented ``octavia.api.drivers.utils`` server-only import. A DIFFERENT missing
module surfacing here is a real signal to investigate, not to stub.
"""

from __future__ import annotations

import sys
from unittest import mock

import pytest
from oslo_config import cfg


@pytest.fixture(autouse=True)
def _amphora_unit_env():
    """Register loxilb oslo opts + stub octavia.api.drivers.utils, reversibly."""
    # (a) Register driver opts + initialize CONF so CONF.config_file resolves.
    #     register_opts is idempotent (per CLAUDE.md), so calling it here is safe
    #     even when another fixture/module already registered the group.
    from octavia_loxilb_driver.common import config as loxilb_config

    loxilb_config.register_opts(cfg.CONF)
    # cfg.CONF([], ...) makes CONF.config_file a valid ([]) [DEFAULT] opt instead
    # of raising NoSuchOptError when BaseLoxiLBComputeTask reads it.
    cfg.CONF([], project="octavia")

    # (b) Stub ONLY the octavia.api.drivers.utils server import path (failover).
    added = []
    for name in (
        "octavia",
        "octavia.api",
        "octavia.api.drivers",
        "octavia.api.drivers.utils",
    ):
        if name not in sys.modules:
            sys.modules[name] = mock.MagicMock()
            added.append(name)

    yield

    for name in added:
        sys.modules.pop(name, None)
    cfg.CONF.reset()
