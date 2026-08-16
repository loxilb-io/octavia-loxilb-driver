#!/usr/bin/env python3
"""Quarantine doc generator and verifier - Phase 1 ARCH-03.

Source-of-truth: pyproject.toml [tool.quarantine.entries] (and
[tool.quarantine.non_import_entries] for documentary, non-Python-import
rows added by Plan 02 Task 2.6). See QUARANTINE.md (generated).
"""
import argparse
import subprocess
import sys
from pathlib import Path

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover - 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
QUARANTINE_DOC = REPO_ROOT / "QUARANTINE.md"
REQUIRED_FIELDS: tuple[str, ...] = (
    "file",
    "symbol",
    "replacement_plan",
    "target_phase",
    "owner",
)
NON_IMPORT_FIELDS: tuple[str, ...] = (
    "symbol",
    "replacement_plan",
    "target_phase",
    "action",
    "owner",
)

HEADER = """# Quarantine: Private-Octavia Imports

**GENERATED. Do not edit by hand.** Source: `pyproject.toml`.
Regenerate: `make quarantine-doc`.

Quarantine is enforced by ruff TID251 (`[tool.ruff.lint.flake8-tidy-imports.banned-api]`).
The lint gate is a CI hard-fail. Adding a new private-octavia import requires:
1. An entry in `[tool.ruff.lint.per-file-ignores]`
2. A matching entry in `[tool.quarantine.entries]` with all five fields below.

## Import quarantine (ruff-enforced)

| File | Symbol | Replacement Plan | Target Phase | Owner |
|------|--------|------------------|--------------|-------|
"""

NON_IMPORT_HEADER = """

## Non-import quarantine (doc-only)

These items are NOT Python imports — they are entry-point / runtime-coupling
items tracked for Phase 1 (CONTRACT-12 deletion) or Phase 3 (DriverLibrary
replacement per RUNTIME-01/07/12). They have no `[tool.ruff.lint.per-file-ignores]`
counterpart because ruff cannot enforce them.

| Identifier | Symbol | Replacement Plan | Target Phase | Action | Owner |
|------------|--------|------------------|--------------|--------|-------|
"""


def _load_entries() -> tuple[dict[str, dict[str, str]],
                             dict[str, list[str]],
                             dict[str, dict[str, str]]]:
    """Read pyproject.toml; return (entries, ignores, non_import_entries)."""
    if not PYPROJECT.is_file():
        sys.stderr.write(f"ERROR: {PYPROJECT} not found\n")
        raise SystemExit(2)
    with PYPROJECT.open("rb") as fh:
        cfg = tomllib.load(fh)
    tool = cfg.get("tool", {})
    quarantine = tool.get("quarantine", {})
    entries = quarantine.get("entries")
    if entries is None:
        sys.stderr.write(
            "ERROR: [tool.quarantine.entries] missing from pyproject.toml\n"
        )
        raise SystemExit(2)
    ruff_lint = tool.get("ruff", {}).get("lint", {})
    ignores = ruff_lint.get("per-file-ignores")
    if ignores is None:
        sys.stderr.write(
            "ERROR: [tool.ruff.lint.per-file-ignores] missing from pyproject.toml\n"
        )
        raise SystemExit(2)
    non_import = quarantine.get("non_import_entries", {})
    return entries, ignores, non_import


def _cross_check(
    entries: dict[str, dict[str, str]], ignores: dict[str, list[str]]
) -> list[str]:
    """Return list of cross-check errors. Empty list = pass."""
    errors: list[str] = []
    # Every TID251-ignored file must have a [tool.quarantine.entries] row.
    for path, codes in ignores.items():
        if "TID251" in codes and path not in entries:
            errors.append(
                f"per-file-ignores lists TID251 for {path!r} but "
                f"[tool.quarantine.entries] has no matching entry"
            )
    # Every [tool.quarantine.entries] row must have a per-file-ignore.
    for path in entries:
        if path not in ignores or "TID251" not in ignores.get(path, []):
            errors.append(
                f"[tool.quarantine.entries] has {path!r} but per-file-ignores "
                f"does not ignore TID251 for it (orphan entry)"
            )
    # Every entry must have all four explicit D-07 fields (file is implicit).
    explicit_fields = ("symbol", "replacement_plan", "target_phase", "owner")
    for path, row in entries.items():
        missing = [f for f in explicit_fields if f not in row]
        if missing:
            errors.append(f"entry {path!r} missing fields: {missing}")
    return errors


def _render(
    entries: dict[str, dict[str, str]],
    non_import: dict[str, dict[str, str]] | None = None,
) -> str:
    """Render QUARANTINE.md content. Deterministic - sorted by key."""
    lines = [HEADER]
    for path in sorted(entries):
        row = entries[path]
        lines.append(
            "| `{path}` | `{symbol}` | {plan} | {phase} | {owner} |\n".format(
                path=path,
                symbol=row.get("symbol", ""),
                plan=row.get("replacement_plan", ""),
                phase=row.get("target_phase", ""),
                owner=row.get("owner", ""),
            )
        )
    if non_import:
        lines.append(NON_IMPORT_HEADER)
        for ident in sorted(non_import):
            row = non_import[ident]
            lines.append(
                "| `{ident}` | `{symbol}` | {plan} | {phase} | {action} | {owner} |\n".format(
                    ident=ident,
                    symbol=row.get("symbol", ""),
                    plan=row.get("replacement_plan", ""),
                    phase=row.get("target_phase", ""),
                    action=row.get("action", ""),
                    owner=row.get("owner", ""),
                )
            )
    return "".join(lines)


def cmd_regenerate(_args: argparse.Namespace) -> int:
    entries, ignores, non_import = _load_entries()
    errors = _cross_check(entries, ignores)
    if errors:
        sys.stderr.write("Cross-check failed:\n")
        for err in errors:
            sys.stderr.write(f"  - {err}\n")
        return 2
    QUARANTINE_DOC.write_text(_render(entries, non_import), encoding="utf-8")
    total = len(entries) + len(non_import)
    print(
        f"Wrote {QUARANTINE_DOC} "
        f"({len(entries)} import entries + {len(non_import)} non-import entries "
        f"= {total} total)"
    )
    return 0


def cmd_verify(_args: argparse.Namespace) -> int:
    rc = cmd_regenerate(_args)
    if rc != 0:
        return rc
    result = subprocess.run(
        ["git", "diff", "--exit-code", str(QUARANTINE_DOC)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.stderr.write(
            "QUARANTINE.md drift detected. pyproject.toml is the source of truth.\n"
            "Run `make quarantine-doc` and commit the regenerated file.\n"
        )
        if result.stdout:
            sys.stderr.write(result.stdout)
        return 1
    return 0


def cmd_verify_fields(args: argparse.Namespace) -> int:
    fields = [f.strip() for f in args.verify_fields.split(",") if f.strip()]
    if not fields:
        sys.stderr.write("ERROR: --verify-fields requires a comma-separated list\n")
        return 2
    entries, _ignores, _non_import = _load_entries()
    errors: list[str] = []
    for path, row in entries.items():
        for field in fields:
            if field == "file":
                # implicit via dict key
                continue
            if field not in row:
                errors.append(f"entry {path!r} missing field {field!r}")
    if errors:
        sys.stderr.write("Field-check failed:\n")
        for err in errors:
            sys.stderr.write(f"  - {err}\n")
        return 1
    print(
        f"All {len(entries)} entries have required fields: {fields}"
    )
    return 0


def cmd_verify_counts(_args: argparse.Namespace) -> int:
    entries, _ignores, non_import = _load_entries()
    n_import_files = len(entries)
    n_non = len(non_import)
    total_rows = n_import_files + n_non
    errors: list[str] = []
    # Floors per plan 02 success criteria + RESEARCH.md verified baseline:
    #   - 18 files in [tool.quarantine.entries] (one row per allowlisted file,
    #     covering the 41 raw import statements grouped by file)
    #   - 6 non-import rows in [tool.quarantine.non_import_entries]
    #     (1 broken entry point + 5 RUNTIME DriverLibrary-replacement targets)
    #   - 24 total rows (which represent ~54 quarantined items including the
    #     41 import statements aggregated across 18 file rows)
    if n_import_files < 18:
        errors.append(
            f"import entries (file rows) count {n_import_files} < floor 18 "
            f"(expected one row per file with private-octavia imports)"
        )
    if n_non < 6:
        errors.append(
            f"non-import entries count {n_non} < floor 6 "
            f"(expected 1 entry-point + 5 RUNTIME rows)"
        )
    if total_rows < 24:
        errors.append(
            f"total rows {total_rows} < floor 24 (18 import-file rows + 6 non-import rows)"
        )
    if errors:
        sys.stderr.write("Count check failed:\n")
        for err in errors:
            sys.stderr.write(f"  - {err}\n")
        return 1
    print(
        f"Counts OK: {n_import_files} import-file rows "
        f"(covering ~41 individual import statements) + {n_non} non-import rows "
        f"= {total_rows} total rows in pyproject.toml "
        f"(~{n_import_files * 2 + n_non} quarantined items)"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="quarantine_check",
        description=(
            "Generate/verify QUARANTINE.md from pyproject.toml "
            "[tool.quarantine.entries] (Phase 1 ARCH-03)."
        ),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--regenerate",
        action="store_true",
        help="Read pyproject.toml and write QUARANTINE.md (overwrite).",
    )
    group.add_argument(
        "--verify",
        action="store_true",
        help=(
            "Regenerate and then `git diff --exit-code QUARANTINE.md` "
            "(CI drift gate)."
        ),
    )
    group.add_argument(
        "--verify-fields",
        metavar="FIELDS",
        help=(
            "Comma-separated field names that every entry must have "
            "(e.g. file,symbol,replacement_plan,target_phase,owner)."
        ),
    )
    group.add_argument(
        "--verify-counts",
        action="store_true",
        help=(
            "Assert minimum row counts in [tool.quarantine.entries] "
            "and [tool.quarantine.non_import_entries]."
        ),
    )
    args = parser.parse_args()
    if args.regenerate:
        return cmd_regenerate(args)
    if args.verify:
        return cmd_verify(args)
    if args.verify_fields:
        return cmd_verify_fields(args)
    if args.verify_counts:
        return cmd_verify_counts(args)
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
