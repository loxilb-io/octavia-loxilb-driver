# Top-level Makefile for octavia-loxilb-driver.
# Phase 1 introduces these two targets. Phase 3 (REPO-04) may add lint/test/build targets;
# keep this file additive - do not delete or rename existing targets without a migration note.
#
# Phase 2 / Plan 02-01 adds the local-only codegen pipeline: swagger 2.0 -> OpenAPI 3.0
# (via swagger2openapi) -> typed Pydantic v2 Python client (via openapi-python-client).
# Per D-29 the CI never installs Node or pipx; it only runs `make codegen-check` which
# is a pure `git diff --exit-code` against the committed artifacts. Per D-30 the tool
# versions are pinned here and locked into the regenerate path.

# Phase 2 codegen tool versions (D-30). Override via env if needed:
#   make codegen SWAGGER2OPENAPI_VERSION=7.0.x OPENAPI_PYTHON_CLIENT_VERSION=0.21.x
SWAGGER2OPENAPI_VERSION ?= 7.0.8
OPENAPI_PYTHON_CLIENT_VERSION ?= 0.21.5
# Phase 14.6 OP-1: the codegen formatting stage is pinned to the same ruff the CI lint
# gate pins (.github/workflows/lint.yml). Run via pipx so no global ruff install is
# required. RESEARCH §R3 runs D/E: 0.6.0 and 0.12.7 both reproduce the committed tree
# byte-for-byte, so this pin is for determinism, not correctness.
RUFF_VERSION ?= 0.12.7
# pipx must run openapi-python-client under a CPython <= 3.12 because 0.21.5 has not
# been tested against 3.13/3.14 (RESEARCH §Environment Availability). Override locally
# if your dev machine pins a different interpreter.
PIPX_PYTHON ?= python3.11

# Phase 14.6 (SWAP-02 / D-03): the codegen input is the PUBLIC loxilb-io/loxilb swagger,
# vendored verbatim into this repo. Provenance, license and integrity: 3rdparty/loxilb/README.md.
# Pinned upstream revision: .loxilb-version. No network and no private-repo access required.
LOXILB_SWAGGER := 3rdparty/loxilb/api/swagger.yml
OPENAPI_IR := build/codegen/openapi-v3.yml
GENERATED_PKG := octavia_loxilb_driver/_loxilb_api
# Phase 14.6 OP-1: ruff config for the codegen formatting stage only. It deliberately
# does NOT exclude $(GENERATED_PKG); the repo pyproject.toml does, which is exactly why
# the stage needs its own config. See the file's header comment.
CODEGEN_RUFF_CONFIG := build/codegen/ruff-codegen.toml

.PHONY: quarantine-doc quarantine-doc-check codegen codegen-check \
	export-manifest-lock export-manifest-check export-verify export-dry-run help

help:
	@echo "Available targets:"
	@echo "  quarantine-doc        Regenerate QUARANTINE.md from pyproject.toml [tool.quarantine.entries]"
	@echo "  quarantine-doc-check  Verify QUARANTINE.md is in sync with pyproject.toml (CI drift gate)"
	@echo "  codegen               Regenerate $(OPENAPI_IR) + $(GENERATED_PKG)/ from $(LOXILB_SWAGGER) (LOCAL ONLY - requires npx + pipx; pipx also runs the pinned ruff formatting stage, no global ruff needed)"
	@echo "  codegen-check         Verify committed codegen artifacts are at HEAD (CI drift gate - no external tools needed)"
	@echo "  export-manifest-lock  Regenerate export/manifest.lock from export/manifest.txt (LOCAL ONLY - review the new file list by hand)"
	@echo "  export-manifest-check Verify export/manifest.lock still matches the allowlist expansion (drift gate)"
	@echo "  export-verify         Verify an assembled export tree is verbatim + allowlist-exact. Requires SRC=<assembled_src> OUT=<assembled_out>"
	@echo "  export-dry-run        Rehearse the whole export pipeline end to end without contacting any remote. Requires REF=<git-ref>"

quarantine-doc:
	python3 scripts/quarantine_check.py --regenerate

quarantine-doc-check:
	python3 scripts/quarantine_check.py --verify

# Phase 14.5 PUB-01 / DE-25 - the export allowlist and its expansion lock.
# Both targets need export/manifest.txt, which is PRIVATE-ONLY and deliberately
# absent from the export. In the public repository they therefore exit 2 with
# "export/manifest.txt not found" - the same LOCAL-ONLY shape `codegen` already
# has. This Makefile ships verbatim under DE-01, so trimming these targets for
# the export is forbidden.
export-manifest-lock:
	python3 scripts/export_manifest.py --regenerate

export-manifest-check:
	python3 scripts/export_manifest.py --verify

# Phase 14.5 PUB-01 / DE-01 - verbatim equivalence + surplus check over an assembled
# export tree. SRC and OUT are the `assembled_src` / `assembled_out` lines that
# scripts/export_assemble.sh prints; both live OUTSIDE this repository (DE-11):
#
#   T=$(mktemp -d)
#   scripts/export_assemble.sh --ref v1.1.0 --out "$$T/tree" > "$$T/asm.txt"
#   make export-verify SRC=$$(grep '^assembled_src=' "$$T/asm.txt" | cut -d= -f2) OUT="$$T/tree"
#
# With SRC unset the script hashes this working tree instead and says so; that is a
# development convenience, never the release path. Same LOCAL-ONLY shape as the two
# targets above: both scripts/export_verify.sh and export/manifest.txt are private-only
# and deliberately absent from the export, so this target cannot run in the public
# repository. This Makefile ships verbatim under DE-01, so trimming it is forbidden.
export-verify:
	scripts/export_verify.sh --all --src "$(SRC)" --out "$(OUT)"

# Phase 14.5 - rehearse the release export procedure end to end: assemble, allowlist
# lock, verbatim + surplus, leak gate, canary mutation, link integrity, release commit,
# the public CI reproduction, and the divergence check. The one step it does not do is
# the write to the public remote, which is the only part that cannot be rehearsed.
# REF is required and has no default: a default would let a rehearsal and a real export
# disagree about what was measured.
#
#   make export-dry-run REF=HEAD        rehearse against the current tree
#   make export-dry-run REF=v1.1.0      what the real release runs
#
# Same LOCAL-ONLY shape as the targets above: scripts/export_dry_run.sh and the allowlist
# it reads are private-only and deliberately absent from the export, so this target
# cannot run in the public repository. This Makefile ships verbatim under DE-01, so
# trimming it for the export is forbidden.
export-dry-run:
	@test -n "$(REF)" || (echo "ERROR: REF is required, e.g. 'make export-dry-run REF=HEAD'" && exit 2)
	scripts/export_dry_run.sh --ref "$(REF)"

# Phase 2 D-29/D-30 - LOCAL-ONLY two-stage codegen.
# Stage 1: swagger 2.0 -> OpenAPI 3.0 IR (committed at $(OPENAPI_IR)).
# Stage 2: OpenAPI 3.0 -> typed Pydantic v2 Python client vendored under $(GENERATED_PKG).
# Stage 2.5 (Phase 14.6 OP-1): explicitly run the generator's two ruff post-hooks
# (import-sorting fix, then format) over $(GENERATED_PKG) with a pinned ruff and a
# codegen-scoped config, because the generator's own invocations are silently excluded
# by the repo pyproject.toml. Without it, regeneration from an UNCHANGED input yields
# 417 spurious diffs across 473 files (14.6-RESEARCH.md §R3).
# Stage 3 (post-generate cleanup): strip generator-emitted pyproject.toml / README.md /
# .gitignore - these carry timestamp-bearing metadata that would break drift detection
# (RESEARCH Pitfall 1). The generated package is committed verbatim per D-31.
codegen:
	@test -f $(LOXILB_SWAGGER) || (echo "ERROR: $(LOXILB_SWAGGER) missing. It is VENDORED and tracked in this repo (Phase 14.6 D-03) - restore it with 'git checkout -- $(LOXILB_SWAGGER)'. See 3rdparty/loxilb/README.md." && exit 1)
	@mkdir -p build/codegen
	npx --yes swagger2openapi@$(SWAGGER2OPENAPI_VERSION) \
		--patch \
		--resolveInternal \
		--outfile $(OPENAPI_IR) \
		$(LOXILB_SWAGGER)
	rm -rf $(GENERATED_PKG)
	# pipx --pip-args 'click<8.2' is a Rule-3 fix: openapi-python-client@0.21.5 imports
	# Typer 0.9.x which calls click.Option(secondary_flag=...). click >= 8.2.0 removed
	# that option, breaking the CLI at import time with "Secondary flag is not valid for
	# non-boolean flag." Pinning click<8.2 inside the pipx venv keeps the generator
	# functional without changing the user-locked tool versions (D-30).
	# Rule-3 fix (Plan 02-01 Task 2): `--meta none` places client.py directly at
	# $(GENERATED_PKG)/client.py instead of nesting it under a generator-named
	# sub-package (e.g. `loxilb_rest_api_client/`). Without `--meta none` the import
	# `from octavia_loxilb_driver._loxilb_api.client import Client` cannot resolve.
	# CORRECTION (Phase 14.6 OP-1, measured — 14.6-RESEARCH.md §R3): `--meta none`
	# removes the project scaffold, it does NOT disable the generator's `ruff`
	# post-step. openapi-python-client@0.21.5 attempts that post-step regardless of
	# `--meta`, printing `Skipping Integration / ruff is not in PATH` when ruff is
	# absent. The earlier claim here ("no ruff post-step") was factually wrong and is
	# precisely what hid the reproducibility trap addressed by stage 2.5 below.
	pipx run --python $(PIPX_PYTHON) --pip-args='click<8.2' openapi-python-client==$(OPENAPI_PYTHON_CLIENT_VERSION) \
		generate \
		--path $(OPENAPI_IR) \
		--meta none \
		--output-path $(GENERATED_PKG) \
		--overwrite
	# Stage 2.5 (Phase 14.6 OP-1): the generator's OWN internal ruff post-steps are a
	# silent NO-OP because pyproject.toml [tool.ruff] extend-exclude lists
	# $(GENERATED_PKG). Reproduce the shape the committed tree actually carries,
	# scoped to the generated package only, with a pinned ruff and its own config.
	# NEVER bulk-format the repo: `ruff format --check .` fails on ~124 pre-existing
	# files at HEAD and is not a CI gate.
	#
	# openapi-python-client@0.21.5 runs TWO post-hooks - an import-sorting
	# `ruff check --fix` and a `ruff format` - which is why it prints "Skipping
	# Integration / ruff is not in PATH" twice. BOTH are reproduced here, in that
	# order. The first is not optional: the generator emits imports unsorted and
	# duplicated (`from typing import cast` on its own line, etc.) and only the
	# isort fix merges and orders them the way the committed tree is written.
	# Format alone leaves 417 of 473 files differing (14.6-RESEARCH.md §R3 run C).
	#
	# `--select I` (not --extend-select) is deliberate: it pins the fix set to
	# import sorting ALONE. The tree was generated at a98c12b when the repo lint
	# config was `select = ["TID251"]`, which produced no diagnostics, so isort was
	# the only autofix it ever received. Widening this to the repo's current
	# select = ["E","F","I","UP","B","SIM","RUF","TID"] would rewrite generated code
	# with fixes it has never carried.
	pipx run ruff==$(RUFF_VERSION) check --no-cache --config $(CODEGEN_RUFF_CONFIG) --select I --fix $(GENERATED_PKG)
	pipx run ruff==$(RUFF_VERSION) format --no-cache --config $(CODEGEN_RUFF_CONFIG) $(GENERATED_PKG)
	# Defense-in-depth: even with `--meta none`, strip any generator-emitted
	# metadata files that could break drift detection (RESEARCH Pitfall 1).
	# `.ruff_cache/` is untracked but NOT gitignore-covered by default, so remove it
	# too in case some ruff invocation ignores `--no-cache`.
	rm -f $(GENERATED_PKG)/pyproject.toml $(GENERATED_PKG)/README.md $(GENERATED_PKG)/.gitignore
	rm -rf $(GENERATED_PKG)/.ruff_cache

# CI-safe drift gate per D-29 - reads only committed artifacts, never calls npx/pipx.
codegen-check:
	@git diff --exit-code -- $(OPENAPI_IR) $(GENERATED_PKG) \
		|| (echo "ERROR: regenerated codegen artifacts differ from committed copies. Run 'make codegen' and commit." && exit 1)
