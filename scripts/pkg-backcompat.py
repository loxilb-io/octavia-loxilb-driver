#!/usr/bin/env python3
"""Config + alembic backward-compatibility checker - Phase 12 PKG-00 (D-14).

Three sub-checks gate the published wheel's backward compatibility against the
last release (v1.0.3) and the operator's deployed state:

  (a) --append-only  AST-extract the [loxilb] option NAMES from
                     `git show v1.0.3:.../common/config.py` and from the current
                     config.py; assert the v1.0.3 name set is a SUBSET of HEAD
                     (append-only). A removed/renamed key silently breaks a
                     deployed v1.0.x octavia.conf (threat T-12-08). AST is used
                     because the opt name is the first positional arg on the
                     line AFTER `cfg.StrOpt(` — a grep returns 0.
                     BASELINE GATE (Phase 14.5 DE-10 / D-04): the PUBLIC
                     repository is fresh-history and its tags start at v1.1.0,
                     so v1.0.3 is unresolvable there. When the tag is missing
                     this sub-check warns and returns 0 instead of raising.
                     Export PKG_BACKCOMPAT_REQUIRE_BASELINE=1 (private CI only
                     — never in the exported .github/workflows/test.yml) to
                     turn that skip back into a hard failure, so a broken
                     `fetch-tags:` cannot quietly void the check (DE-28).

  (b) --alembic-linear  Parse octavia_loxilb_driver/db/migrations/versions/*.py
                     revision/down_revision pairs; assert exactly one head, a
                     single linear chain (each down_revision chains to its
                     predecessor), no duplicate revision ids, no cycles, and
                     chain length == file count. REFRAMED per RESEARCH Reality
                     Flag 6: NO v1.0.x alembic baseline exists (migrations were
                     added on this branch post-v1.0.3) so this is an INTERNAL
                     linearity check, NOT a diff against a prior head. A
                     branched/rewritten chain corrupts operator DB upgrades
                     (threat T-12-10).

  (c) --config-load  Register the [loxilb] opt group on a fresh oslo.config
                     ConfigOpts and parse a v1.0.x-shaped octavia.conf fixture
                     (the 42 v1.0.3 keys); assert no error on 1.1.0 (T-12-08).

  --all              Run all three; returns the worst exit code.
"""

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CONFIG_PY = REPO_ROOT / "octavia_loxilb_driver" / "common" / "config.py"
MIGRATIONS_DIR = (
    REPO_ROOT / "octavia_loxilb_driver" / "db" / "migrations" / "versions"
)
DEFAULT_CONF_FIXTURE = (
    REPO_ROOT / "tests" / "unit" / "contract" / "fixtures" / "octavia_v1_0_x.conf"
)
V103_TAG = "v1.0.3"
V103_CONFIG_PATH = "octavia_loxilb_driver/common/config.py"
BASELINE_ENV = "PKG_BACKCOMPAT_REQUIRE_BASELINE"


# --------------------------------------------------------------------------- #
# (a) append-only [loxilb] opt-name diff (AST, not grep)
# --------------------------------------------------------------------------- #
def extract_opt_names_from_source(source: str) -> set[str]:
    """Return the set of cfg.*Opt() positional NAME args found in `source`.

    Matches any Call whose func is an attribute ending in "Opt" (StrOpt, IntOpt,
    BoolOpt, ListOpt, ...) and grabs args[0] when it is a string Constant.
    """
    tree = ast.parse(source)
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr.endswith("Opt")
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            names.add(node.args[0].value)
    return names


def baseline_available() -> bool:
    """True iff the V103_TAG baseline object is resolvable in this repo.

    The public repository is fresh-history (Phase 14.5 DE-10) and its tags start
    at v1.1.0 (D-04 forbids synthesizing back-dated tags), so v1.0.3 cannot
    exist there. Private CI fetches tags (`fetch-tags: true`), so the check
    stays effective where it matters. Set PKG_BACKCOMPAT_REQUIRE_BASELINE=1 to
    turn a missing baseline into a hard failure.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{V103_TAG}^{{commit}}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def baseline_required() -> bool:
    """True iff BASELINE_ENV asks for a missing baseline to be a hard failure."""
    return os.environ.get(BASELINE_ENV, "") not in ("", "0", "false", "False")


def v103_config_source() -> str:
    """Return the v1.0.3 common/config.py source via `git show`.

    Callers must gate on baseline_available() first; the RuntimeError below is
    deliberately kept loud so that a tag that IS present but unreadable for some
    other reason never degrades into a silent skip.
    """
    result = subprocess.run(
        ["git", "show", f"{V103_TAG}:{V103_CONFIG_PATH}"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git show {V103_TAG}:{V103_CONFIG_PATH} failed: {result.stderr.strip()}"
        )
    return result.stdout


def diff_append_only(baseline: set[str], current: set[str]) -> int:
    """Assert baseline ⊆ current. Return 0 if so, 1 naming any removed key."""
    removed = sorted(baseline - current)
    if removed:
        print(
            "APPEND-ONLY VIOLATION: [loxilb] option(s) removed/renamed since "
            f"v1.0.3: {', '.join(removed)}",
            file=sys.stderr,
        )
        return 1
    added = len(current) - len(baseline)
    print(
        f"Append-only OK: all {len(baseline)} v1.0.3 [loxilb] option name(s) "
        f"present in HEAD ({len(current)} total, {added} added)."
    )
    return 0


def check_append_only() -> int:
    """Compare v1.0.3 [loxilb] opt names against current config.py."""
    if not baseline_available():
        if baseline_required():
            print(
                f"ERROR: baseline tag {V103_TAG} required but absent "
                f"({BASELINE_ENV} is set)",
                file=sys.stderr,
            )
            return 1
        print(
            f"WARNING: baseline tag {V103_TAG} not present in this repository; "
            f"skipping the append-only config check. This is expected in the "
            f"public fresh-history repository. Set {BASELINE_ENV}=1 to make "
            f"this a hard failure.",
            file=sys.stderr,
        )
        return 0
    baseline = extract_opt_names_from_source(v103_config_source())
    current = extract_opt_names_from_source(CONFIG_PY.read_text())
    return diff_append_only(baseline, current)


# --------------------------------------------------------------------------- #
# (b) alembic internal-linearity check (REFRAMED — no v1.0.x baseline exists)
# --------------------------------------------------------------------------- #
def _extract_revisions(versions_dir: Path) -> list[dict[str, str | None]]:
    """Parse each *.py for module-level revision / down_revision string consts."""
    revs: list[dict[str, str | None]] = []
    for path in sorted(versions_dir.glob("*.py")):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text())
        rev: dict[str, str | None] = {"revision": None, "down_revision": None}
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id in rev:
                        val = node.value
                        if isinstance(val, ast.Constant) and isinstance(
                            val.value, str
                        ):
                            rev[tgt.id] = val.value
                        elif isinstance(val, ast.Constant) and val.value is None:
                            rev[tgt.id] = None
        if rev["revision"] is not None:
            rev["_file"] = path.name
            revs.append(rev)
    return revs


def check_alembic_linear(versions_dir: Path | None = None) -> int:
    """Assert a single, linear, non-rewritten alembic chain. Return 0/1."""
    versions_dir = versions_dir or MIGRATIONS_DIR
    revs = _extract_revisions(versions_dir)

    if not revs:
        print(
            f"ALEMBIC: no migration files found under {versions_dir}",
            file=sys.stderr,
        )
        return 1

    rev_ids = [r["revision"] for r in revs]
    # No duplicate revision ids.
    if len(rev_ids) != len(set(rev_ids)):
        dups = sorted({r for r in rev_ids if rev_ids.count(r) > 1})
        print(
            f"ALEMBIC: duplicate revision id(s): {', '.join(dups)}",
            file=sys.stderr,
        )
        return 1

    rev_set = set(rev_ids)
    down_revisions = [r["down_revision"] for r in revs]

    # Single head: exactly one revision that no other lists as down_revision.
    referenced = {d for d in down_revisions if d is not None}
    heads = sorted(rev_set - referenced)
    if len(heads) != 1:
        print(
            f"ALEMBIC: expected exactly one head, found {len(heads)}: "
            f"{', '.join(heads)}",
            file=sys.stderr,
        )
        return 1

    # Single root: exactly one down_revision is None.
    roots = [r["revision"] for r in revs if r["down_revision"] is None]
    if len(roots) != 1:
        print(
            f"ALEMBIC: expected exactly one root (down_revision=None), found "
            f"{len(roots)}: {', '.join(roots)}",
            file=sys.stderr,
        )
        return 1

    # Every non-None down_revision must point to a known revision (no dangling).
    for r in revs:
        dr = r["down_revision"]
        if dr is not None and dr not in rev_set:
            print(
                f"ALEMBIC: revision {r['revision']} has dangling "
                f"down_revision {dr}",
                file=sys.stderr,
            )
            return 1

    # No branch point: each revision is referenced as down_revision at most once.
    for d in referenced:
        if down_revisions.count(d) > 1:
            print(
                f"ALEMBIC: branch point — revision {d} is the down_revision of "
                f"multiple migrations",
                file=sys.stderr,
            )
            return 1

    # Walk root -> head; chain length must equal file count (no cycle/orphan).
    by_down: dict[str | None, str] = {
        r["down_revision"]: r["revision"] for r in revs
    }
    chain = []
    cursor: str | None = None  # start from root (down_revision None)
    seen: set[str] = set()
    while cursor in by_down:
        nxt = by_down[cursor]
        if nxt in seen:
            print(f"ALEMBIC: cycle detected at {nxt}", file=sys.stderr)
            return 1
        seen.add(nxt)
        chain.append(nxt)
        cursor = nxt
    if len(chain) != len(revs):
        print(
            f"ALEMBIC: chain length {len(chain)} != file count {len(revs)} "
            f"(orphan or break in the chain)",
            file=sys.stderr,
        )
        return 1

    print(
        f"Alembic linear OK: single head {heads[0]}, linear chain "
        f"{' -> '.join(chain)} ({len(chain)} revisions, no branch/rewrite)."
    )
    return 0


# --------------------------------------------------------------------------- #
# (c) config-load — register [loxilb] opts on a fresh ConfigOpts and parse
# --------------------------------------------------------------------------- #
def check_config_load(conf_path: Path | None = None) -> int:
    """Register the current [loxilb] opt group + parse a v1.0.x conf. Return 0/1."""
    conf_path = conf_path or DEFAULT_CONF_FIXTURE
    if not conf_path.exists():
        print(f"CONFIG-LOAD: fixture not found: {conf_path}", file=sys.stderr)
        return 1
    try:
        from oslo_config import cfg

        from octavia_loxilb_driver.common import config as loxilb_config

        # Fresh ConfigOpts so we don't pollute / depend on global cfg.CONF state.
        fresh = cfg.ConfigOpts()
        fresh.register_group(loxilb_config.loxilb_group)
        fresh.register_opts(
            loxilb_config.loxilb_opts, group=loxilb_config.loxilb_group
        )
        # Parse the v1.0.x-shaped conf. Accessing an opt forces value coercion,
        # which is where a removed/retyped key would surface.
        fresh(["--config-file", str(conf_path)])
        _ = fresh.loxilb.api_endpoints
        _ = fresh.loxilb.default_topology
        _ = fresh.loxilb.nat_mode
    except Exception as exc:
        print(
            f"CONFIG-LOAD: v1.0.x octavia.conf failed to load on HEAD: "
            f"{type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1

    print(
        f"Config-load OK: v1.0.x-shaped {conf_path.name} registered + parsed "
        f"cleanly on the current [loxilb] opt group."
    )
    return 0


# --------------------------------------------------------------------------- #
# --all
# --------------------------------------------------------------------------- #
def run_all(conf_path: Path | None = None) -> int:
    worst = 0
    worst = max(worst, check_append_only())
    worst = max(worst, check_alembic_linear())
    worst = max(worst, check_config_load(conf_path=conf_path))
    return worst


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="pkg-backcompat",
        description=(
            "Verify config + migration backward-compatibility of the published "
            "wheel (PKG-00 D-14): append-only [loxilb] keys, linear alembic "
            "chain, and v1.0.x octavia.conf load."
        ),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--append-only",
        action="store_true",
        help="Assert v1.0.3 [loxilb] option names ⊆ HEAD names (AST diff).",
    )
    group.add_argument(
        "--alembic-linear",
        action="store_true",
        help="Assert the on-branch alembic chain is single-head + linear.",
    )
    group.add_argument(
        "--config-load",
        action="store_true",
        help="Assert a v1.0.x-shaped octavia.conf registers + parses on 1.1.0.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Run all three sub-checks; return the worst exit code.",
    )

    args = parser.parse_args()

    if args.all:
        return run_all()
    if args.append_only:
        return check_append_only()
    if args.alembic_linear:
        return check_alembic_linear()
    if args.config_load:
        return check_config_load()

    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
