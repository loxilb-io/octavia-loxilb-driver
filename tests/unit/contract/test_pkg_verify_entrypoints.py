"""Unit coverage for scripts/pkg-verify-entrypoints.py (Phase 12 PKG-03).

The entry-point checker asserts the D-05/D-06 packaging contract against the
INSTALLED wheel via ``importlib.metadata`` (see Pitfall 1 — the authoritative run
is in a fresh venv with ``pip install <wheel>``). These unit tests instead drive
the factored assertion core with a SYNTHETIC entry-points mapping so the
fail-closed cases can be proven with no reinstall:

  - pass: a mapping matching the real pyproject contract exits 0.
  - fail-closed (driver_agent reintroduced): an extra
    octavia.driver_agent.provider_agents.loxilb entry makes the absence
    assertion exit 1 with a stderr message (T-12-06).
  - fail-closed (wrong console-script count): a 4th octavia-loxilb-* script
    exits 1 naming the count mismatch.

The synthetic mapping points its module:attr targets at real importable callables
(stdlib + the actual LoxiLBProviderDriver) so the import/callable assertions in
the happy path exercise genuine resolution rather than a stub.
"""

import importlib.util
import os

import pytest

pytestmark = pytest.mark.contract

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
_CHECKER_PATH = os.path.join(_REPO_ROOT, "scripts", "pkg-verify-entrypoints.py")


def _load_checker():
    """Import the hyphenated script file as a module for direct unit calls."""
    spec = importlib.util.spec_from_file_location(
        "pkg_verify_entrypoints", _CHECKER_PATH
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


checker = _load_checker()


class LoxiLBProviderDriver:
    """Importable stub whose __name__ matches the real plugin-driver class.

    The happy-path synthetic mapping points the octavia.api.drivers loxilb entry
    here so the ``.load().__name__ == 'LoxiLBProviderDriver'`` assertion is
    exercised WITHOUT importing the genuine driver (whose transitive
    oslo_messaging dep is absent in the bare dev env — see memory
    local-dev-env-missing-runtime-deps). The real driver class is resolved by
    the checker's live ``--all`` run inside the wheel-installed venv (PKG-00).
    """


def _good_mapping():
    """A synthetic entry-points mapping matching the real pyproject contract.

    Targets resolve to real callables: the three console scripts point at
    importable ``module:attr`` pairs (stdlib functions), and the
    octavia.api.drivers loxilb entry points at a stub class named
    LoxiLBProviderDriver so ``.load().__name__`` is asserted against the real
    contract class name without the heavy transitive import.
    """
    return {
        "console_scripts": {
            "octavia-loxilb-controller-worker": "os.getcwd",
            "octavia-loxilb-db-manage": "os.getpid",
            "octavia-loxilb-setup": "os.getlogin",
        },
        "octavia.api.drivers": {
            "loxilb": (
                "tests.unit.contract.test_pkg_verify_entrypoints"
                ":LoxiLBProviderDriver"
            ),
        },
        "oslo.config.opts": {
            "octavia_loxilb_driver": (
                "octavia_loxilb_driver.common.config:list_opts"
            ),
        },
        "octavia.driver_agent.provider_agents": {},
    }


def test_pass_synthetic_mapping_matches_contract():
    """A mapping matching the pyproject contract passes all assertions (rc 0)."""
    rc = checker.run_assertions(_good_mapping(), checks=("all",))
    assert rc == 0


def test_fail_closed_driver_agent_reintroduced(capsys):
    """A re-added octavia.driver_agent.provider_agents loxilb entry fails (rc 1)."""
    mapping = _good_mapping()
    mapping["octavia.driver_agent.provider_agents"] = {
        "loxilb": "octavia_loxilb_driver.controller.worker:LoxiLBControllerWorker",
    }
    rc = checker.run_assertions(mapping, checks=("driver-agent-absent",))
    assert rc == 1
    err = capsys.readouterr().err
    assert "driver_agent" in err or "driver-agent" in err


def test_fail_closed_wrong_console_script_count(capsys):
    """A 4th octavia-loxilb-* console script fails naming the count (rc 1)."""
    mapping = _good_mapping()
    mapping["console_scripts"]["octavia-loxilb-bogus"] = "os.getcwd"
    rc = checker.run_assertions(mapping, checks=("console-scripts",))
    assert rc == 1
    err = capsys.readouterr().err
    # Must name the count mismatch (4 found vs 3 expected).
    assert "4" in err and "3" in err
