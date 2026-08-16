#!/usr/bin/env bash
# pkg-verify-deps.sh — Phase 12 PKG-02 fresh-venv wheel clean-import proof.
#
# Proves the dependency truth of the BUILT WHEEL (not the source tree, Pitfall 1):
#   1. The legacy dep sources stay DELETED — no repo-root setup.py, no repo-root
#      requirements.txt, no octavia_loxilb_driver/setup.py (T-12-04: a reintroduced
#      file would create a second, drifting dependency source). NOTE: the
#      console-script module octavia_loxilb_driver/cmd/setup.py is NOT a packaging
#      setup.py and is intentionally left alone.
#   2. The wheel installs into a THROWAWAY venv (pip install <wheel>, NOT -e .), so
#      the pyproject [project.dependencies] floor set resolves exactly as an operator
#      receives it.
#   3. oslo_messaging — the crash-without-it dep (T-12-05) — imports inside that venv,
#      proving it is present in the resolved [project.dependencies] set; and the wheel
#      package imports as installed.
#
# Why oslo_messaging (not octavia_loxilb_driver.controller.queue.consumer): the consumer
# module transitively imports octavia.common.base_taskflow — the octavia SERVER, which is
# a runtime co-requisite NOT a pip dependency (ARCH-03 quarantine; CLAUDE.md "octavia
# (server) — NOT pinned but required"). So that module can never import from pyproject
# deps ALONE in a wheel-only venv. PKG-02's truth is "oslo.messaging is in the resolved
# environment" (it was consolidated into pyproject in Phase 3); we prove exactly that by
# importing oslo_messaging from the wheel's declared dependency floor, which is what
# crashes the driver at runtime if missing.
#
# Pitfall 1: every in-venv check runs with cwd OUTSIDE the repo (--root /) so Python
# imports the INSTALLED wheel, never the source tree that happens to sit on cwd.
#
# WHEEL_PATH (env, optional): point at the shipped wheel so PKG-00/PKG-04 can reuse
#   this against the published artifact. Default = the dist/*.whl glob (built here
#   via `python -m build --wheel` if absent).
#
# Exit: 0 on success, 1 with stderr detail on any failure.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

PY="${PYTHON:-python3}"

log()  { printf '[pkg-verify-deps] %s\n' "$*"; }
fail() { printf '[pkg-verify-deps] ERROR: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Step 1 — legacy dep sources must stay deleted (T-12-04).
# ---------------------------------------------------------------------------
log "[1/4] asserting no legacy dependency-source files exist"
LEGACY_FILES=(
    "${REPO_ROOT}/setup.py"
    "${REPO_ROOT}/requirements.txt"
    "${REPO_ROOT}/octavia_loxilb_driver/setup.py"
)
for f in "${LEGACY_FILES[@]}"; do
    if [[ -f "${f}" ]]; then
        fail "legacy dependency-source file reintroduced: ${f} (T-12-04 — pyproject.toml is the single source of truth; delete it)"
    fi
done
log "      ok — pyproject.toml is the single dependency source"

# ---------------------------------------------------------------------------
# Step 2 — locate (or build) the wheel.
# ---------------------------------------------------------------------------
log "[2/4] locating the built wheel"
WHEEL="${WHEEL_PATH:-}"
if [[ -z "${WHEEL}" ]]; then
    # shellcheck disable=SC2012
    WHEEL="$(ls -1 "${REPO_ROOT}"/dist/octavia_loxilb_driver-*-py3-none-any.whl 2>/dev/null | head -n1 || true)"
fi
if [[ -z "${WHEEL}" || ! -f "${WHEEL}" ]]; then
    log "      no wheel found — building via 'python -m build --wheel'"
    ( cd "${REPO_ROOT}" && "${PY}" -m build --wheel ) \
        || fail "wheel build failed (python -m build --wheel)"
    # shellcheck disable=SC2012
    WHEEL="$(ls -1 "${REPO_ROOT}"/dist/octavia_loxilb_driver-*-py3-none-any.whl 2>/dev/null | head -n1 || true)"
fi
[[ -n "${WHEEL}" && -f "${WHEEL}" ]] || fail "no wheel available after build (looked under ${REPO_ROOT}/dist)"
log "      wheel = ${WHEEL}"

# ---------------------------------------------------------------------------
# Step 3 — fresh venv, install the wheel, prove the imports.
# ---------------------------------------------------------------------------
VENV_DIR="$(mktemp -d "${TMPDIR:-/tmp}/pkg-verify-deps.XXXXXX")"
cleanup() { rm -rf "${VENV_DIR}"; }
trap cleanup EXIT

log "[3/4] creating throwaway venv at ${VENV_DIR} and installing the wheel"
"${PY}" -m venv "${VENV_DIR}" || fail "could not create venv at ${VENV_DIR}"
VENV_PY="${VENV_DIR}/bin/python"

"${VENV_PY}" -m pip install -q -U pip "setuptools>=64" wheel \
    || fail "failed to upgrade pip/setuptools/wheel in the throwaway venv"

# Install the WHEEL (not -e .) so the pyproject dependency floor resolves.
"${VENV_PY}" -m pip install -q "${WHEEL}" \
    || fail "wheel install failed — pyproject [project.dependencies] did not resolve cleanly (${WHEEL})"

log "[4/4] importing the wheel package + the oslo.messaging crash-without-it dep"
# Run with cwd at filesystem root (Pitfall 1) so the INSTALLED wheel is imported,
# not the source tree that sits on the repo-root cwd.
( cd / && "${VENV_PY}" -c "import octavia_loxilb_driver; print(octavia_loxilb_driver.__file__)" ) \
    || fail "the installed wheel package octavia_loxilb_driver did not import in the clean venv"
# oslo_messaging crashes the driver at runtime if missing (T-12-05); prove the wheel's
# declared [project.dependencies] floor resolved it.
( cd / && "${VENV_PY}" -c "import oslo_messaging; import importlib.metadata as m; print('oslo_messaging', m.version('oslo.messaging'))" ) \
    || fail "oslo_messaging not importable in the clean venv — the crash-without-it dep (T-12-05) is missing from the resolved [project.dependencies] set"

log "PASS — wheel installs cleanly, oslo.messaging present, no legacy dep files"
exit 0
