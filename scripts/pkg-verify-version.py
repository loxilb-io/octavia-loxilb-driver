#!/usr/bin/env python3
"""LoxiLB packaging version-coherence verifier - Phase 12 PKG-01.

Proves the single-authoritative-version invariant (D-01) and the absence of
the vestigial ``setuptools_scm`` build-system requirement (D-02). Two argparse
modes plus an aggregator:
  --version-coherence  Assert version.py __version__ == constants.DRIVER_VERSION
                       == EXPECTED_VERSION, and the pyproject dynamic-version
                       attr== string points at octavia_loxilb_driver.version.__version__.
  --no-setuptools-scm  Assert no element of [build-system].requires contains the
                       substring "setuptools_scm".
  --all                Run both sequentially; returns the worst exit code.

Exit codes: 0 pass / 1 assertion failure (detail on stderr) / 2 usage or
missing input. Mirrors scripts/gap_register_check.py's CLI skeleton.
"""
import argparse
import sys
from pathlib import Path
from typing import Any

# tomllib on 3.11+; fall back to tomli on the 3.10 build host
# (analog scripts/release-pypi.sh:71-72).
try:
    import tomllib  # type: ignore
except ModuleNotFoundError:  # pragma: no cover - exercised on 3.10 hosts only
    import tomli as tomllib  # type: ignore

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PYPROJECT = REPO_ROOT / "pyproject.toml"

# Make the in-tree package importable when this script is invoked directly
# (`python scripts/pkg-verify-version.py ...`) from any cwd.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# The single authoritative version this milestone publishes (D-07).
EXPECTED_VERSION = "1.1.0"

# The dynamic-version attr= string [tool.setuptools.dynamic] must resolve to.
EXPECTED_VERSION_ATTR = "octavia_loxilb_driver.version.__version__"


def _load_pyproject(path: Path) -> dict[str, Any]:
    """Parse a pyproject.toml file. SystemExit(2) if missing/unreadable."""
    if not path.is_file():
        sys.stderr.write(f"ERROR: pyproject.toml not found at {path}\n")
        raise SystemExit(2)
    with path.open("rb") as fh:
        return tomllib.load(fh)


def cmd_version_coherence(args: argparse.Namespace) -> int:
    """Assert all version surfaces agree on EXPECTED_VERSION (D-01/D-07).

    Surfaces checked:
      1. octavia_loxilb_driver.version.__version__ == EXPECTED_VERSION
      2. octavia_loxilb_driver.common.constants.DRIVER_VERSION == __version__
         (constants imports it, so this proves the single-source fan-out)
      3. pyproject [tool.setuptools.dynamic].version.attr == EXPECTED_VERSION_ATTR
    """
    from octavia_loxilb_driver import version
    from octavia_loxilb_driver.common import constants

    violations = []

    if version.__version__ != EXPECTED_VERSION:
        violations.append(
            f"version.py __version__={version.__version__!r} "
            f"!= expected {EXPECTED_VERSION!r}"
        )

    if version.__version__ != constants.DRIVER_VERSION:
        violations.append(
            f"version drift: constants.DRIVER_VERSION="
            f"{constants.DRIVER_VERSION!r} != version.__version__="
            f"{version.__version__!r} (single-source invariant broken)"
        )

    pyproject_path = Path(args.pyproject) if args.pyproject else DEFAULT_PYPROJECT
    pp = _load_pyproject(pyproject_path)
    try:
        attr = pp["tool"]["setuptools"]["dynamic"]["version"]["attr"]
    except (KeyError, TypeError):
        attr = None
    if attr != EXPECTED_VERSION_ATTR:
        violations.append(
            f"[tool.setuptools.dynamic].version.attr={attr!r} "
            f"!= expected {EXPECTED_VERSION_ATTR!r}"
        )

    if violations:
        sys.stderr.write(
            "VERSION COHERENCE FAILURE (D-01/D-07):\n"
            + "\n".join(f"  {v}" for v in violations)
            + "\n"
        )
        return 1

    print(
        f"Version coherence OK: version.py == constants.DRIVER_VERSION == "
        f"{EXPECTED_VERSION}; dynamic attr -> {EXPECTED_VERSION_ATTR}"
    )
    return 0


def cmd_no_setuptools_scm(args: argparse.Namespace) -> int:
    """Assert no [build-system].requires element contains "setuptools_scm" (D-02)."""
    pyproject_path = Path(args.pyproject) if args.pyproject else DEFAULT_PYPROJECT
    pp = _load_pyproject(pyproject_path)
    requires = pp.get("build-system", {}).get("requires", [])

    offenders = [r for r in requires if "setuptools_scm" in r]
    if offenders:
        sys.stderr.write(
            "D-02 violation: setuptools_scm still in [build-system].requires:\n"
            + "\n".join(f"  {o}" for o in offenders)
            + "\n"
        )
        return 1

    print("No-setuptools_scm OK: [build-system].requires is free of setuptools_scm")
    return 0


def main() -> int:
    """Entry point with argparse. Returns exit code 0/1/2."""
    parser = argparse.ArgumentParser(
        prog="pkg-verify-version",
        description=(
            "Verify version coherence across version.py / constants / pyproject "
            "and the absence of setuptools_scm (Phase 12 PKG-01, D-01/D-02/D-07)."
        ),
    )
    parser.add_argument(
        "--pyproject",
        metavar="PATH",
        default=None,
        help=(
            "Path to a pyproject.toml to parse (default: repo-root pyproject.toml). "
            "Used by the unit test to point the parser at broken fixtures."
        ),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--version-coherence",
        action="store_true",
        help=(
            "Assert version.py __version__ == constants.DRIVER_VERSION == "
            f"{EXPECTED_VERSION!r}, and the pyproject dynamic-version attr points "
            "at octavia_loxilb_driver.version.__version__. Exits 0/1."
        ),
    )
    group.add_argument(
        "--no-setuptools-scm",
        action="store_true",
        help=(
            "Assert no [build-system].requires element contains 'setuptools_scm' "
            "(D-02). Exits 0 if absent, 1 with the offending element(s) on stderr."
        ),
    )
    group.add_argument(
        "--all",
        action="store_true",
        help=(
            "Run --version-coherence and --no-setuptools-scm sequentially. "
            "Returns the worst exit code."
        ),
    )

    args = parser.parse_args()

    if args.all:
        worst = 0
        worst = max(worst, cmd_version_coherence(args))
        worst = max(worst, cmd_no_setuptools_scm(args))
        return worst

    if args.version_coherence:
        return cmd_version_coherence(args)
    if args.no_setuptools_scm:
        return cmd_no_setuptools_scm(args)

    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
