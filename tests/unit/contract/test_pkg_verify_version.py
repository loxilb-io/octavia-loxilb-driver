"""Unit tests for scripts/pkg-verify-version.py (Phase 12 PKG-01, D-01/D-02/D-07).

Drives the version-coherence checker the way tests/contract/test_version_contracts.py
drives the adapter factory: fail-closed, fixture-driven, no live stack and no
subprocess. The pass-case exercises the real repo tree (post-edit it must report
1.1.0 with no setuptools_scm); the fail-closed cases write temporary pyproject
fixtures and invoke the checker's command functions directly.
"""
import argparse
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract

# The checker has a hyphenated filename (not importable as a module name), so
# load it by path the way an operator would run it.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_CHECKER_PATH = _REPO_ROOT / "scripts" / "pkg-verify-version.py"

_spec = importlib.util.spec_from_file_location("pkg_verify_version", _CHECKER_PATH)
pkg_verify_version = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pkg_verify_version)


def _ns(**kwargs):
    """Build an argparse.Namespace with a default pyproject=None."""
    kwargs.setdefault("pyproject", None)
    return argparse.Namespace(**kwargs)


# --- Behavior 1: pass-case on the real (post-edit) tree -----------------------


def test_version_coherence_passes_on_real_tree():
    """version.py == constants.DRIVER_VERSION == EXPECTED_VERSION and the
    dynamic attr is wired correctly -> exit 0 on the live repo tree.

    This is the RED driver: until version.py is bumped to 1.1.0 (Task 2) the
    real tree reports 1.0.0 and this assertion fails.
    """
    rc = pkg_verify_version.cmd_version_coherence(_ns())
    assert rc == 0


def test_no_setuptools_scm_passes_on_real_tree():
    """The live pyproject [build-system].requires must be free of setuptools_scm.

    RED driver for D-02: until the element is removed (Task 2) this fails.
    """
    rc = pkg_verify_version.cmd_no_setuptools_scm(_ns())
    assert rc == 0


def test_all_aggregator_passes_on_real_tree():
    """The --all aggregator returns the worst (0) exit code on the post-edit tree."""
    rc = max(
        pkg_verify_version.cmd_version_coherence(_ns()),
        pkg_verify_version.cmd_no_setuptools_scm(_ns()),
    )
    assert rc == 0


# --- Behavior 2: fail-closed when setuptools_scm is reintroduced --------------

_PYPROJECT_WITH_SCM = """\
[build-system]
requires = ["setuptools>=64", "wheel", "setuptools_scm[toml]>=6.2"]
build-backend = "setuptools.build_meta"

[tool.setuptools.dynamic]
version = {attr = "octavia_loxilb_driver.version.__version__"}
"""

_PYPROJECT_NO_SCM = """\
[build-system]
requires = ["setuptools>=64", "wheel"]
build-backend = "setuptools.build_meta"

[tool.setuptools.dynamic]
version = {attr = "octavia_loxilb_driver.version.__version__"}
"""


def test_no_setuptools_scm_fails_closed_when_reintroduced(tmp_path, capsys):
    """A pyproject fixture whose requires lists setuptools_scm exits 1 with a
    stderr message naming the D-02 violation."""
    fixture = tmp_path / "pyproject.toml"
    fixture.write_text(_PYPROJECT_WITH_SCM)

    rc = pkg_verify_version.cmd_no_setuptools_scm(_ns(pyproject=str(fixture)))
    assert rc == 1
    err = capsys.readouterr().err
    assert "D-02" in err
    assert "setuptools_scm" in err


def test_no_setuptools_scm_passes_on_clean_fixture(tmp_path):
    """The same checker exits 0 against a fixture with setuptools_scm removed."""
    fixture = tmp_path / "pyproject.toml"
    fixture.write_text(_PYPROJECT_NO_SCM)

    rc = pkg_verify_version.cmd_no_setuptools_scm(_ns(pyproject=str(fixture)))
    assert rc == 0


# --- Behavior 3: fail-closed on version drift ---------------------------------


def test_version_coherence_fails_closed_on_attr_drift(tmp_path, capsys):
    """A fixture whose dynamic-version attr points at the wrong module exits 1
    with a drift message on stderr."""
    fixture = tmp_path / "pyproject.toml"
    fixture.write_text(
        '[build-system]\n'
        'requires = ["setuptools>=64", "wheel"]\n\n'
        "[tool.setuptools.dynamic]\n"
        'version = {attr = "octavia_loxilb_driver.WRONG.__version__"}\n'
    )

    rc = pkg_verify_version.cmd_version_coherence(_ns(pyproject=str(fixture)))
    assert rc == 1
    err = capsys.readouterr().err
    assert "VERSION COHERENCE FAILURE" in err
    assert "attr" in err


def test_version_coherence_fails_closed_on_version_drift(monkeypatch, capsys):
    """If a version surface disagrees with EXPECTED_VERSION the checker exits 1.

    Simulates the constants-reports-1.0.0-while-version.py-reports-1.1.0 drift
    by monkeypatching the imported version surface to a mismatched value.
    """
    from octavia_loxilb_driver import version as _version

    monkeypatch.setattr(_version, "__version__", "0.0.0-drift", raising=True)

    rc = pkg_verify_version.cmd_version_coherence(_ns())
    assert rc == 1
    err = capsys.readouterr().err
    assert "VERSION COHERENCE FAILURE" in err


# --- CLI contract -------------------------------------------------------------


def test_missing_pyproject_exits_2(tmp_path):
    """Pointing the parser at a non-existent pyproject raises SystemExit(2)."""
    missing = tmp_path / "does-not-exist.toml"
    with pytest.raises(SystemExit) as excinfo:
        pkg_verify_version.cmd_no_setuptools_scm(_ns(pyproject=str(missing)))
    assert excinfo.value.code == 2
