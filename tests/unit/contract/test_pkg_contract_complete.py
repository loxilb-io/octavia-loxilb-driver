# tests/unit/contract/test_pkg_contract_complete.py
"""Unit tests for scripts/pkg-contract-complete.py (PKG-00 D-15).

Exercises the ProviderDriver contract-completeness checker:
  (a) PASS: the real LoxiLBProviderDriver overrides every public ProviderDriver
      method EXCEPT the whitelisted ``create_vip_port``, and none of those
      overrides contains a bare ``raise NotImplementedError``.
  (b) FAIL-CLOSED (leak): a stub driver whose ``member_create`` body is
      ``raise NotImplementedError`` makes the core return 1, naming the method.
  (c) PASS (L7 UnsupportedOptionError is NOT a leak): an override that raises
      ``UnsupportedOptionError`` passes — only NotImplementedError variants are
      forbidden (the L7 methods raise UnsupportedOptionError by contract).
  (d) FAIL-CLOSED (missing override): a stub missing a non-whitelisted method
      override makes the core return 1, naming the missing method.

The script is loaded by file path (hyphenated filename is not import-safe).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import octavia_lib.api.drivers.exceptions as driver_exceptions

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "pkg-contract-complete.py"


def _load_checker():
    """Load scripts/pkg-contract-complete.py as a module by file path."""
    spec = importlib.util.spec_from_file_location("pkg_contract_complete", SCRIPT_PATH)
    assert spec and spec.loader, f"cannot load {SCRIPT_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------- #
# The synthetic abstract surface used by the fail-closed stub cases. Keeping it
# tiny keeps the stubs readable; the checker core takes (driver_cls, abstract).
# --------------------------------------------------------------------------- #
_ABSTRACT = {"create_vip_port", "loadbalancer_create", "member_create"}


class _GoodStub:
    """Overrides every non-whitelisted method cleanly; inherits create_vip_port."""

    def loadbalancer_create(self, loadbalancer):
        return {"id": loadbalancer}

    def member_create(self, member):
        return {"id": member}


class _LeakStub:
    """member_create leaks NotImplementedError — must be flagged."""

    def loadbalancer_create(self, loadbalancer):
        return {"id": loadbalancer}

    def member_create(self, member):
        raise NotImplementedError("not done yet")


class _UnsupportedOptStub:
    """member_create raises UnsupportedOptionError — the L7 contracted signal."""

    def loadbalancer_create(self, loadbalancer):
        return {"id": loadbalancer}

    def member_create(self, member):
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string="not in v1"
        )


class _MissingOverrideStub:
    """Missing member_create override entirely — must be flagged."""

    def loadbalancer_create(self, loadbalancer):
        return {"id": loadbalancer}


# --------------------------------------------------------------------------- #
# (a) PASS on the real driver
# --------------------------------------------------------------------------- #
def test_real_driver_passes():
    mod = _load_checker()
    rc = mod.check_contract_complete(mod.LoxiLBProviderDriver, mod.abstract_methods())
    assert rc == 0


def test_create_vip_port_whitelisted():
    mod = _load_checker()
    assert "create_vip_port" in mod.ALLOWED_INHERITED


# --------------------------------------------------------------------------- #
# (b) FAIL-CLOSED: NotImplementedError leak
# --------------------------------------------------------------------------- #
def test_notimplemented_leak_fails(capsys):
    mod = _load_checker()
    rc = mod.check_contract_complete(_LeakStub, _ABSTRACT)
    assert rc == 1
    out = capsys.readouterr()
    combined = out.out + out.err
    assert "member_create" in combined


# --------------------------------------------------------------------------- #
# (c) PASS: UnsupportedOptionError is NOT a leak
# --------------------------------------------------------------------------- #
def test_unsupported_option_not_a_leak():
    mod = _load_checker()
    rc = mod.check_contract_complete(_UnsupportedOptStub, _ABSTRACT)
    assert rc == 0


# --------------------------------------------------------------------------- #
# (d) FAIL-CLOSED: missing non-whitelisted override
# --------------------------------------------------------------------------- #
def test_missing_override_fails(capsys):
    mod = _load_checker()
    rc = mod.check_contract_complete(_MissingOverrideStub, _ABSTRACT)
    assert rc == 1
    out = capsys.readouterr()
    combined = out.out + out.err
    assert "member_create" in combined


# --------------------------------------------------------------------------- #
# Sanity: the good stub passes against the synthetic abstract set.
# --------------------------------------------------------------------------- #
def test_good_stub_passes():
    mod = _load_checker()
    rc = mod.check_contract_complete(_GoodStub, _ABSTRACT)
    assert rc == 0
