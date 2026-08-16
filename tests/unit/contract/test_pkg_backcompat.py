# tests/unit/contract/test_pkg_backcompat.py
"""Unit tests for scripts/pkg-backcompat.py (PKG-00 D-14).

Three sub-checks, each with a pass + a fail-closed case:

  append-only ([loxilb] opt names, threat T-12-08):
    (1) PASS: AST-extracted current config.py names ⊇ v1.0.3 names.
    (2) FAIL-CLOSED: a synthetic "current" config missing one v1.0.3 name
        makes the diff core return 1, naming the removed key.

  alembic linearity (threat T-12-10):
    (3) PASS: the real 0001→0004 chain has a single head, linear down_revision
        links, no duplicate revision ids.
    (4) FAIL-CLOSED: a synthetic two-head migrations dir returns 1.

  config-load (threat T-12-08):
    (5) PASS: register_opts of the [loxilb] group + parse of a v1.0.x-shaped
        octavia.conf fixture raises no error on 1.1.0.

  baseline availability (Phase 14.5 DE-10 / D-04):
    (6) The v1.0.3 baseline tag cannot exist in the fresh-history PUBLIC
        repository. The two baseline-dependent cases skip there and the
        PKG_BACKCOMPAT_REQUIRE_BASELINE escape hatch turns that skip back into
        a hard failure, so the skip can never silently hide a regression in
        private CI (DE-28: a gate that cannot be observed failing is not a
        gate).

The script is loaded by file path (hyphenated filename is not import-safe).
"""

from __future__ import annotations

import importlib.util
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = REPO_ROOT / "scripts" / "pkg-backcompat.py"
FIXTURE_CONF = Path(__file__).resolve().parent / "fixtures" / "octavia_v1_0_x.conf"


def _load_checker():
    spec = importlib.util.spec_from_file_location("pkg_backcompat", SCRIPT_PATH)
    assert spec and spec.loader, f"cannot load {SCRIPT_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _require_baseline_or_skip(mod):
    """Skip when the v1.0.3 baseline object is unreachable, unless forced.

    Public (fresh-history) checkouts start their tags at v1.1.0, so `git show
    v1.0.3:...` cannot resolve there. Private CI fetches tags, so the check
    stays effective where it matters; PKG_BACKCOMPAT_REQUIRE_BASELINE=1 makes
    the absence a hard failure so a broken `fetch-tags:` cannot degrade the
    gate into a silent skip.
    """
    if mod.baseline_available():
        return
    if mod.baseline_required():
        pytest.fail(
            f"{mod.BASELINE_ENV} is set but the {mod.V103_TAG} baseline tag is "
            "absent — private CI must fetch tags (fetch-tags: true)"
        )
    pytest.skip(f"{mod.V103_TAG} baseline tag not present (public fresh-history repo)")


# --------------------------------------------------------------------------- #
# (1) append-only PASS — real tree
# --------------------------------------------------------------------------- #
def test_append_only_real_tree_passes():
    mod = _load_checker()
    _require_baseline_or_skip(mod)
    rc = mod.check_append_only()
    assert rc == 0


def test_append_only_reports_42_v103_names():
    mod = _load_checker()
    _require_baseline_or_skip(mod)
    v103 = mod.extract_opt_names_from_source(mod.v103_config_source())
    assert len(v103) == 42


# --------------------------------------------------------------------------- #
# (2) append-only FAIL-CLOSED — synthetic current missing a v1.0.3 name
# --------------------------------------------------------------------------- #
def test_append_only_removed_key_fails(capsys):
    mod = _load_checker()
    baseline = {"api_endpoints", "api_timeout", "rpc_topic"}
    current = {"api_endpoints", "api_timeout"}  # rpc_topic removed
    rc = mod.diff_append_only(baseline, current)
    assert rc == 1
    combined = "".join(capsys.readouterr())
    assert "rpc_topic" in combined


# --------------------------------------------------------------------------- #
# (3) alembic linear PASS — real migrations tree
# --------------------------------------------------------------------------- #
def test_alembic_real_chain_linear():
    mod = _load_checker()
    rc = mod.check_alembic_linear()
    assert rc == 0


# --------------------------------------------------------------------------- #
# (4) alembic FAIL-CLOSED — synthetic two-head migrations dir
# --------------------------------------------------------------------------- #
def test_alembic_two_heads_fails(tmp_path, capsys):
    mod = _load_checker()
    versions = tmp_path / "versions"
    versions.mkdir()
    # 0001 root; 0002a and 0002b both chain off 0001 => two heads (branch point).
    (versions / "0001_root.py").write_text(
        textwrap.dedent(
            '''
            revision = "0001"
            down_revision = None
            '''
        )
    )
    (versions / "0002a_branch.py").write_text(
        textwrap.dedent(
            '''
            revision = "0002a"
            down_revision = "0001"
            '''
        )
    )
    (versions / "0002b_branch.py").write_text(
        textwrap.dedent(
            '''
            revision = "0002b"
            down_revision = "0001"
            '''
        )
    )
    rc = mod.check_alembic_linear(versions_dir=versions)
    assert rc == 1
    combined = "".join(capsys.readouterr())
    assert "head" in combined.lower()


def test_alembic_duplicate_revision_fails(tmp_path):
    mod = _load_checker()
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "0001_root.py").write_text('revision = "0001"\ndown_revision = None\n')
    (versions / "0001_dup.py").write_text('revision = "0001"\ndown_revision = None\n')
    rc = mod.check_alembic_linear(versions_dir=versions)
    assert rc == 1


# --------------------------------------------------------------------------- #
# (5) config-load PASS — v1.0.x-shaped octavia.conf
# --------------------------------------------------------------------------- #
def test_config_load_v1_0_x_passes():
    mod = _load_checker()
    rc = mod.check_config_load(conf_path=FIXTURE_CONF)
    assert rc == 0


# --------------------------------------------------------------------------- #
# --all PASS — real tree
# --------------------------------------------------------------------------- #
def test_all_real_tree_passes():
    # Deliberately NOT guarded by _require_baseline_or_skip. Call graph:
    # run_all() -> check_append_only(), which already returns 0 + a stderr
    # warning when the baseline tag is missing, so this stays green on a
    # fresh-history checkout while still exercising --alembic-linear and
    # --config-load there. With PKG_BACKCOMPAT_REQUIRE_BASELINE=1 and no tag
    # check_append_only() returns 1 and this test fails, which is the
    # intended direction.
    mod = _load_checker()
    rc = mod.run_all(conf_path=FIXTURE_CONF)
    assert rc == 0


# --------------------------------------------------------------------------- #
# (6) baseline availability gate — Phase 14.5 DE-10 / D-04 / DE-28
# --------------------------------------------------------------------------- #
def test_baseline_available_matches_an_independent_tag_probe():
    """baseline_available() must track reality, not a hardcoded answer.

    Deliberately NOT `assert baseline_available() is True`: that would be
    correct in the private repo and would RED the public fresh-history one,
    which is the very failure this plan removes. Instead we cross-check against
    a DIFFERENT git mechanism — `git tag --list` reads the refs namespace,
    while baseline_available() resolves the tag to a commit OBJECT — so the
    assertion is meaningful in BOTH repos and still catches a helper stubbed to
    a constant. A ref that exists without its object (a shallow/partial fetch)
    fails here loudly, which is the correct direction: that is precisely the
    state in which the append-only check would be silently skipping while a tag
    appears to be present.

    The anti-vacuity guarantee for private CI is not this test — it is
    PKG_BACKCOMPAT_REQUIRE_BASELINE=1, wired in Plan 06 (DE-28).
    """
    mod = _load_checker()
    listed = subprocess.run(
        ["git", "tag", "--list", mod.V103_TAG],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    tag_ref_exists = bool(listed.stdout.strip())
    assert mod.baseline_available() is tag_ref_exists


def test_append_only_skips_without_baseline(monkeypatch, capsys):
    """No tag + not required => rc 0 and a warning, never a RuntimeError."""
    mod = _load_checker()
    monkeypatch.setattr(mod, "baseline_available", lambda: False)
    monkeypatch.setattr(mod, "baseline_required", lambda: False)
    rc = mod.check_append_only()
    assert rc == 0
    combined = "".join(capsys.readouterr())
    assert mod.V103_TAG in combined
    assert mod.BASELINE_ENV in combined


def test_append_only_fails_without_baseline_when_required(monkeypatch, capsys):
    """No tag + PKG_BACKCOMPAT_REQUIRE_BASELINE set => rc 1, not a skip."""
    mod = _load_checker()
    monkeypatch.setattr(mod, "baseline_available", lambda: False)
    monkeypatch.setattr(mod, "baseline_required", lambda: True)
    rc = mod.check_append_only()
    assert rc == 1
    combined = "".join(capsys.readouterr())
    assert mod.V103_TAG in combined


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, False),
        ("", False),
        ("0", False),
        ("false", False),
        ("False", False),
        ("1", True),
        ("true", True),
        ("yes", True),
    ],
)
def test_baseline_required_reads_the_env_var(monkeypatch, raw, expected):
    mod = _load_checker()
    if raw is None:
        monkeypatch.delenv(mod.BASELINE_ENV, raising=False)
    else:
        monkeypatch.setenv(mod.BASELINE_ENV, raw)
    assert mod.baseline_required() is expected
