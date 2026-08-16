#!/usr/bin/env python3
"""Entry-point + console-script contract verifier - Phase 12 PKG-03 (D-05/D-06).

Resolves every declared entry point from INSTALLED dist metadata
(``importlib.metadata.entry_points()``) and asserts the packaging contract:

  * exactly three ``octavia-loxilb-*`` console scripts
    {octavia-loxilb-controller-worker, octavia-loxilb-db-manage,
    octavia-loxilb-setup}, each whose ``module:attr`` target imports and is
    callable (D-05);
  * the ``octavia.api.drivers`` ``loxilb`` plugin loads to a class named
    ``LoxiLBProviderDriver``;
  * an ``oslo.config.opts`` entry named ``octavia_loxilb_driver`` exists
    (mirrored from setup.py, D-04);
  * ``octavia.driver_agent.provider_agents`` has NO ``loxilb`` entry — the
    drifted/broken driver_agent hook was deleted in Phase 1 and must STAY absent
    (D-06, T-12-06).

AUTHORITATIVE RUN (Pitfall 1): ``importlib.metadata.entry_points()`` reads the
INSTALLED dist metadata. Run this checker INSIDE a fresh venv that has
``pip install <the built wheel>`` (the same wheel scripts/pkg-verify-deps.sh
validates and PKG-04 publishes) — NOT from the source tree, where editable or
absent metadata would hide a drift between pyproject and the published wheel.

ENVIRONMENT NOTE for ``--console-scripts`` / ``--all``: the three console-script
target modules (``octavia_loxilb_driver.cmd.*``) transitively import the octavia
SERVER (e.g. ``octavia.common.service``), which is a runtime co-requisite of the
control plane and intentionally NOT a pip dependency (ARCH-03 quarantine). So the
``--console-scripts`` import+callable assertion only passes in an environment that
also has octavia-server installed — i.e. a real Octavia control-plane / the PKG-00
validation box. In a bare wheel-only venv ``--plugin-drivers``,
``--driver-agent-absent`` and ``--oslo-opts`` pass and the console-script NAMES +
COUNT still resolve from dist metadata, but importing their targets fails closed
(correct safety behaviour) until octavia-server is present. The offline gate for
the assertion logic is tests/unit/contract/test_pkg_verify_entrypoints.py (synthetic
mapping, no server needed).

argparse modes (mutually exclusive, --all runs every check, worst exit code):
  --console-scripts     exactly the 3 D-05 console scripts, each importable.
  --plugin-drivers      octavia.api.drivers loxilb -> LoxiLBProviderDriver.
  --driver-agent-absent octavia.driver_agent.provider_agents loxilb ABSENT.
  --oslo-opts           oslo.config.opts octavia_loxilb_driver present.
  --all                 run all four; returns the worst exit code.

Exit codes: 0 pass, 1 assertion failure, 2 usage error.
"""
import argparse
import importlib
import sys
from collections.abc import Iterable

# The D-05 console-script contract (pyproject.toml [project.scripts]).
EXPECTED_CONSOLE_SCRIPTS = {
    "octavia-loxilb-controller-worker",
    "octavia-loxilb-db-manage",
    "octavia-loxilb-setup",
}
PLUGIN_DRIVER_CLASS = "LoxiLBProviderDriver"
OSLO_OPTS_NAME = "octavia_loxilb_driver"

ALL_CHECKS = (
    "console-scripts",
    "plugin-drivers",
    "driver-agent-absent",
    "oslo-opts",
)


def _load_target(spec: str):
    """Import a ``module:attr`` (or ``module.attr``) entry-point target.

    Returns the resolved attribute. Raises on import/attribute failure so the
    caller's check fails closed.
    """
    if ":" in spec:
        mod_name, attr = spec.split(":", 1)
    else:
        mod_name, attr = spec.rsplit(".", 1)
    module = importlib.import_module(mod_name)
    # Support dotted attribute paths (e.g. "Class.method").
    obj = module
    for part in attr.split("."):
        obj = getattr(obj, part)
    return obj


def _check_console_scripts(mapping: dict[str, dict[str, str]]) -> int:
    """Exactly the 3 D-05 octavia-loxilb-* scripts, each importable + callable."""
    scripts = {
        name: spec
        for name, spec in mapping.get("console_scripts", {}).items()
        if name.startswith("octavia-loxilb-")
    }
    found = set(scripts)
    if found != EXPECTED_CONSOLE_SCRIPTS:
        sys.stderr.write(
            "CONSOLE-SCRIPT MISMATCH\n"
            f"  Expected {len(EXPECTED_CONSOLE_SCRIPTS)}: "
            f"{sorted(EXPECTED_CONSOLE_SCRIPTS)}\n"
            f"  Found {len(found)}: {sorted(found)}\n"
            f"  missing: {sorted(EXPECTED_CONSOLE_SCRIPTS - found)}\n"
            f"  extra:   {sorted(found - EXPECTED_CONSOLE_SCRIPTS)}\n"
        )
        return 1

    for name, spec in scripts.items():
        try:
            target = _load_target(spec)
        except Exception as exc:
            sys.stderr.write(
                f"CONSOLE-SCRIPT TARGET UNIMPORTABLE: {name} -> {spec}: {exc}\n"
            )
            return 1
        if not callable(target):
            sys.stderr.write(
                f"CONSOLE-SCRIPT TARGET NOT CALLABLE: {name} -> {spec}\n"
            )
            return 1

    print(
        f"Console scripts OK: {sorted(found)} (all 3 import + callable)"
    )
    return 0


def _check_plugin_drivers(mapping: dict[str, dict[str, str]]) -> int:
    """octavia.api.drivers loxilb loads to a class named LoxiLBProviderDriver."""
    drivers = mapping.get("octavia.api.drivers", {})
    spec = drivers.get("loxilb")
    if not spec:
        sys.stderr.write(
            "PLUGIN-DRIVER MISSING: no octavia.api.drivers 'loxilb' entry\n"
        )
        return 1
    try:
        loaded = _load_target(spec)
    except Exception as exc:
        sys.stderr.write(
            f"PLUGIN-DRIVER UNIMPORTABLE: loxilb -> {spec}: {exc}\n"
        )
        return 1
    name = getattr(loaded, "__name__", None)
    if name != PLUGIN_DRIVER_CLASS:
        sys.stderr.write(
            f"PLUGIN-DRIVER WRONG CLASS: loxilb -> {spec} loaded "
            f"{name!r}, expected {PLUGIN_DRIVER_CLASS!r}\n"
        )
        return 1
    print(f"Plugin driver OK: octavia.api.drivers loxilb -> {PLUGIN_DRIVER_CLASS}")
    return 0


def _check_driver_agent_absent(mapping: dict[str, dict[str, str]]) -> int:
    """octavia.driver_agent.provider_agents must have NO loxilb entry (D-06)."""
    agents = mapping.get("octavia.driver_agent.provider_agents", {})
    if agents:
        sys.stderr.write(
            "DRIVER-AGENT ENTRY PRESENT (D-06 violation): the broken "
            "octavia.driver_agent.provider_agents hook was deleted in Phase 1 "
            f"and must stay absent, but found: {sorted(agents)}\n"
        )
        return 1
    print(
        "Driver-agent OK: octavia.driver_agent.provider_agents has no entries "
        "(D-06 absence preserved)"
    )
    return 0


def _check_oslo_opts(mapping: dict[str, dict[str, str]]) -> int:
    """oslo.config.opts must expose an octavia_loxilb_driver entry (D-04)."""
    opts = mapping.get("oslo.config.opts", {})
    if OSLO_OPTS_NAME not in opts:
        sys.stderr.write(
            "OSLO-OPTS MISSING: no oslo.config.opts "
            f"{OSLO_OPTS_NAME!r} entry (found: {sorted(opts)})\n"
        )
        return 1
    print(f"oslo.config.opts OK: {OSLO_OPTS_NAME} present")
    return 0


_CHECK_FUNCS = {
    "console-scripts": _check_console_scripts,
    "plugin-drivers": _check_plugin_drivers,
    "driver-agent-absent": _check_driver_agent_absent,
    "oslo-opts": _check_oslo_opts,
}


def run_assertions(
    mapping: dict[str, dict[str, str]], checks: Iterable[str] = ("all",)
) -> int:
    """Run the requested checks against a {group: {name: spec}} mapping.

    Factored out so the unit test can drive the assertions with a synthetic
    mapping (no reinstall). ``checks`` is an iterable of check names or
    ``("all",)``. Returns the worst exit code.
    """
    requested = list(checks)
    if "all" in requested:
        requested = list(ALL_CHECKS)
    worst = 0
    for name in requested:
        func = _CHECK_FUNCS.get(name)
        if func is None:
            sys.stderr.write(f"unknown check: {name}\n")
            worst = max(worst, 2)
            continue
        worst = max(worst, func(mapping))
    return worst


def _collect_installed_mapping() -> dict[str, dict[str, str]]:
    """Build a {group: {name: value}} mapping from INSTALLED dist metadata.

    Reads ``importlib.metadata.entry_points()`` (Pitfall 1 — authoritative
    against the installed wheel, not the source tree).
    """
    from importlib.metadata import entry_points

    groups = (
        "console_scripts",
        "octavia.api.drivers",
        "oslo.config.opts",
        "octavia.driver_agent.provider_agents",
    )
    eps = entry_points()
    mapping: dict[str, dict[str, str]] = {}
    for group in groups:
        mapping[group] = {
            e.name: e.value for e in eps.select(group=group)
        }
    return mapping


def main() -> int:
    """argparse entry point. Returns exit code 0/1/2."""
    parser = argparse.ArgumentParser(
        prog="pkg-verify-entrypoints",
        description=(
            "Verify the octavia-loxilb-driver entry-point + console-script "
            "contract (PKG-03, D-05/D-06) against INSTALLED dist metadata. "
            "Run inside a fresh venv with the built wheel installed (Pitfall 1)."
        ),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--console-scripts",
        action="store_true",
        help="Assert exactly the 3 D-05 octavia-loxilb-* console scripts, "
        "each importable + callable.",
    )
    group.add_argument(
        "--plugin-drivers",
        action="store_true",
        help="Assert octavia.api.drivers loxilb loads to LoxiLBProviderDriver.",
    )
    group.add_argument(
        "--driver-agent-absent",
        action="store_true",
        help="Assert octavia.driver_agent.provider_agents has no loxilb entry "
        "(D-06).",
    )
    group.add_argument(
        "--oslo-opts",
        action="store_true",
        help="Assert oslo.config.opts octavia_loxilb_driver entry exists.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Run all four checks; returns the worst exit code.",
    )

    args = parser.parse_args()

    if args.all:
        selected = ("all",)
    elif args.console_scripts:
        selected = ("console-scripts",)
    elif args.plugin_drivers:
        selected = ("plugin-drivers",)
    elif args.driver_agent_absent:
        selected = ("driver-agent-absent",)
    elif args.oslo_opts:
        selected = ("oslo-opts",)
    else:  # pragma: no cover - argparse requires one
        parser.print_usage(sys.stderr)
        return 2

    mapping = _collect_installed_mapping()
    return run_assertions(mapping, checks=selected)


if __name__ == "__main__":
    sys.exit(main())
