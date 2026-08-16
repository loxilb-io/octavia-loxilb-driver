#!/usr/bin/env python3
"""ProviderDriver contract-completeness checker - Phase 12 PKG-00 (D-15).

Asserts that ``LoxiLBProviderDriver`` overrides every public method of the
octavia-lib ``ProviderDriver`` ABC EXCEPT the whitelisted ``create_vip_port``
(Octavia owns VIP port creation — the base method raises NotImplementedError by
design and the LoxiLB driver intentionally does NOT override it; RESEARCH
Reality Flag 8), and that none of those overrides leaks a bare
``raise NotImplementedError`` (which would wedge an LB in PENDING_* forever —
threat T-12-09).

NotImplementedError *variants* are forbidden in any non-whitelisted override:
  - ``raise NotImplementedError``
  - ``raise driver_exceptions.NotImplemented``
  - ``raise exceptions.NotImplemented``
``UnsupportedOptionError`` is NOT a leak — it is the contracted "not in v1"
signal the L7 methods (l7policy_*, l7rule_*) raise, and must pass (T-12-11 is
narrowly accepted by the create_vip_port whitelist, nothing else).

argparse modes:
  --no-notimplemented-leak  Run the contract-completeness check against the real
                            LoxiLBProviderDriver. Exits 0 if complete, 1 on any
                            missing override or NotImplementedError leak.
  --all                     Same single check (alias for symmetry with the
                            sibling pkg-backcompat.py --all); returns its exit
                            code.
"""

import argparse
import inspect
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# --------------------------------------------------------------------------- #
# Octavia server-side stub fallback (mirrors tests/conftest.py). The driver's
# module-level imports (``from octavia.common import constants`` / ``rpc``)
# need to resolve even when the full OpenStack control-plane is not installed.
# No-op when octavia is importable (the live/testbed env). pytest applies the
# conftest stubs before this module loads; this guard covers the standalone CLI.
# --------------------------------------------------------------------------- #
def _ensure_octavia_stubs() -> None:
    try:
        import octavia

        return
    except Exception:
        pass
    from unittest import mock

    octavia = mock.MagicMock(name="octavia")
    octavia.common.constants.RPC_NAMESPACE_CONTROLLER_AGENT = "loxilb_controller_agent"
    octavia.common.rpc.get_client = mock.MagicMock(return_value=mock.MagicMock())
    for name, obj in (
        ("octavia", octavia),
        ("octavia.common", octavia.common),
        ("octavia.common.constants", octavia.common.constants),
        ("octavia.common.rpc", octavia.common.rpc),
        ("octavia.db", octavia.db),
        ("octavia.db.repositories", octavia.db.repositories),
        ("octavia.common.base_taskflow", octavia.common.base_taskflow),
        ("octavia.controller", octavia.controller),
        ("octavia.controller.worker", octavia.controller.worker),
        ("octavia.controller.worker.v2", octavia.controller.worker.v2),
        ("octavia.controller.worker.v2.flows", octavia.controller.worker.v2.flows),
        ("octavia.common.service", octavia.common.service),
    ):
        sys.modules.setdefault(name, obj)


_ensure_octavia_stubs()

from octavia_lib.api.drivers import provider_base  # noqa: E402

from octavia_loxilb_driver.driver.provider_driver import (  # noqa: E402
    LoxiLBProviderDriver,
)

# create_vip_port is intentionally inherited (Octavia creates the VIP port).
# This is the ONE narrowly-scoped, documented accepted false-positive (T-12-11).
ALLOWED_INHERITED: set[str] = {"create_vip_port"}

# Substrings that constitute a NotImplementedError leak in an override body.
# UnsupportedOptionError is deliberately absent (L7 contracted signal).
_FORBIDDEN_LEAKS = (
    "raise NotImplementedError",
    "raise driver_exceptions.NotImplemented",
    "raise exceptions.NotImplemented",
)


def abstract_methods() -> set[str]:
    """Return the public method names of the octavia-lib ProviderDriver ABC.

    Public == not starting with ``_``. Uses ``inspect.getmembers`` /
    ``inspect.isfunction`` (mirrors test_contract_compliance.py's introspection).
    """
    return {
        name
        for name, _fn in inspect.getmembers(
            provider_base.ProviderDriver, inspect.isfunction
        )
        if not name.startswith("_")
    }


def _override_leaks(fn) -> bool:
    """True if the override's source contains a forbidden NotImplementedError."""
    try:
        src = inspect.getsource(fn)
    except (OSError, TypeError):
        # No source available (C-implemented / builtin) — cannot be a leak.
        return False
    return any(token in src for token in _FORBIDDEN_LEAKS)


def check_contract_complete(driver_cls, abstract: set[str]) -> int:
    """Core checker. Returns 0 if complete, 1 on any violation.

    For every method in ``abstract - ALLOWED_INHERITED``:
      * the driver class MUST define an override (present in its own __dict__),
      * the override's source MUST NOT contain a forbidden NotImplementedError.

    ``create_vip_port`` (and anything in ALLOWED_INHERITED) is allowed to be
    inherited (no override required, not leak-checked).
    """
    required = sorted(abstract - ALLOWED_INHERITED)
    missing = []
    leaks = []

    for name in required:
        override = driver_cls.__dict__.get(name)
        if override is None:
            missing.append(name)
            continue
        if _override_leaks(override):
            leaks.append(name)

    if missing or leaks:
        if missing:
            print(
                "CONTRACT INCOMPLETE: missing override(s): "
                + ", ".join(missing),
                file=sys.stderr,
            )
        if leaks:
            print(
                "CONTRACT INCOMPLETE: NotImplementedError leak(s): "
                + ", ".join(leaks),
                file=sys.stderr,
            )
        return 1

    print(
        f"Contract complete: {len(required)} ProviderDriver method(s) overridden "
        f"with no NotImplementedError leak "
        f"(whitelisted inherited: {', '.join(sorted(ALLOWED_INHERITED))})."
    )
    return 0


def main() -> int:
    """Entry point with argparse. Returns exit code 0/1/2."""
    parser = argparse.ArgumentParser(
        prog="pkg-contract-complete",
        description=(
            "Verify LoxiLBProviderDriver implements the full octavia-lib "
            "ProviderDriver contract (PKG-00 D-15): every public ABC method "
            "except the whitelisted create_vip_port is overridden without a "
            "NotImplementedError leak."
        ),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--no-notimplemented-leak",
        action="store_true",
        help=(
            "Run the contract-completeness check against LoxiLBProviderDriver. "
            "Exits 0 if every non-whitelisted method is overridden without a "
            "NotImplementedError leak, 1 otherwise."
        ),
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Alias for --no-notimplemented-leak (the single D-15 check).",
    )

    args = parser.parse_args()

    if args.all or args.no_notimplemented_leak:
        return check_contract_complete(LoxiLBProviderDriver, abstract_methods())

    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
