# tests/unit/cmd/test_db_manage.py
"""CLI invocation regression tests for ``octavia-loxilb-db-manage``.

Targets Gap D (CR-02 + WR-03) from 02-VERIFICATION.md:

* CR-02: ``parse_known_args(sys.argv[1:])`` fails when invoked as documented
  (``--config-file /etc/octavia/octavia.conf upgrade head``) because oslo.config
  does not strip ``sys.argv`` after consuming flags. ``_filter_oslo_argv`` must
  be added to drop ``--config-file`` / ``--config-dir`` (and their values)
  before argparse sees them.
* WR-03: ``script_location`` must be the absolute, cwd-independent
  ``SCRIPT_LOCATION`` constant exported by ``octavia_loxilb_driver.db.check``,
  not the relative string ``octavia_loxilb_driver/db/migrations`` that breaks
  whenever the process working directory is not the repo root (e.g., systemd
  ``WorkingDirectory=/``).
"""

import os

import pytest


def test_argv_strips_oslo_flags() -> None:
    """``--config-file`` and its value token must be stripped from argv."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv(
        ["--config-file", "/etc/octavia/octavia.conf", "upgrade", "head"]
    )

    assert result == ["upgrade", "head"], (
        f"Expected ['upgrade', 'head'], got {result!r}"
    )


def test_argv_strips_config_dir() -> None:
    """``--config-dir`` and its value token must be stripped from argv."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv(["--config-dir", "/etc/octavia/", "current"])

    assert result == ["current"], f"Expected ['current'], got {result!r}"


def test_argv_strips_equals_form() -> None:
    """``--config-file=VALUE`` (single token, equals form) must be stripped."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv(
        ["--config-file=/etc/octavia/octavia.conf", "downgrade", "-1"]
    )

    assert result == ["downgrade", "-1"], (
        f"Expected ['downgrade', '-1'], got {result!r}"
    )


def test_argv_leaves_other_flags_intact() -> None:
    """Non-oslo flags pass through unchanged (positive control for WR-NEW-01).

    NOTE: ``--debug`` is now a known oslo.log boolean flag (WR-NEW-01) and
    therefore IS stripped. Use a flag the filter MUST NOT recognise (e.g.
    ``--unknown-flag``) for the passthrough assertion.
    """
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv(["--unknown-flag", "value", "upgrade", "head"])

    assert result == ["--unknown-flag", "value", "upgrade", "head"], (
        f"Expected ['--unknown-flag', 'value', 'upgrade', 'head'], got {result!r}"
    )


# ---------------------------------------------------------------------------
# IN-W5-01 (02-VERIFICATION.md): supplement the single-case
# test_argv_leaves_other_flags_intact with parametric coverage of multiple
# non-oslo flag patterns + positional tokens. If a future PR adds a NEW
# oslo flag to _OSLO_FLAGS_WITH_VALUE or _OSLO_BOOLEAN_FLAGS and forgets to
# update both frozensets, the appropriate parametric case here will FAIL —
# surfacing the regression at CI time.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv_in", "expected_out"),
    [
        (["--help"], ["--help"]),
        (["-h"], ["-h"]),
        (
            ["upgrade", "--revision", "0001"],
            ["upgrade", "--revision", "0001"],
        ),
        (
            ["--foo-bar", "value", "subcommand"],
            ["--foo-bar", "value", "subcommand"],
        ),
        (["--unknown=value", "current"], ["--unknown=value", "current"]),
        (
            ["history", "--limit", "10"],
            ["history", "--limit", "10"],
        ),
    ],
)
def test_argv_passthrough_for_multiple_non_oslo_flags(argv_in, expected_out):
    """IN-W5-01: non-oslo CLI flags + positional tokens pass through unchanged.

    Supplements the single-case test_argv_leaves_other_flags_intact with
    parametric coverage of multiple non-oslo flag patterns. If a future
    PR adds a NEW oslo flag to _OSLO_FLAGS_WITH_VALUE or _OSLO_BOOLEAN_FLAGS
    and forgets to update both frozensets, the appropriate parametric case
    here will FAIL — surfacing the regression at CI time.
    """
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    assert _filter_oslo_argv(argv_in) == expected_out


# ---------------------------------------------------------------------------
# WR-NEW-01: extended allowlist covers documented oslo.config + oslo.log CLI
# surface. Source attribution: oslo_config.cfg.register_cli_opts +
# oslo_log.log.register_options as of oslo.config 8+ / oslo.log 4+.
# ---------------------------------------------------------------------------


# Value-taking flags: assert both spaced (``--flag VALUE``) and =value form
# (``--flag=VALUE``) are stripped. Each tuple is (flag, sample_value).
_VALUE_TAKING_CASES = [
    ("--config-file", "/etc/octavia/octavia.conf"),
    ("--config-dir", "/etc/octavia/"),
    ("--log-file", "/var/log/octavia/loxilb-db.log"),
    ("--log-config-append", "/etc/octavia/log.conf"),
    ("--log-dir", "/var/log/octavia/"),
    ("--log-format", "%(asctime)s"),
    ("--syslog-log-facility", "LOG_LOCAL0"),
]


@pytest.mark.parametrize("flag,value", _VALUE_TAKING_CASES)
def test_argv_strips_extended_oslo_flags_spaced(flag: str, value: str) -> None:
    """Each documented value-taking oslo flag is stripped in spaced form."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv([flag, value, "upgrade", "head"])

    assert result == ["upgrade", "head"], (
        f"Expected ['upgrade', 'head'] after stripping {flag!r} {value!r}, "
        f"got {result!r}"
    )


@pytest.mark.parametrize("flag,value", _VALUE_TAKING_CASES)
def test_argv_strips_extended_oslo_flags_equals(flag: str, value: str) -> None:
    """Each documented value-taking oslo flag is stripped in =value form."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv([f"{flag}={value}", "upgrade", "head"])

    assert result == ["upgrade", "head"], (
        f"Expected ['upgrade', 'head'] after stripping {flag}={value!r}, "
        f"got {result!r}"
    )


# Boolean flags: a single bare token with no following value.
_BOOLEAN_CASES = [
    "--debug",
    "--nodebug",
    "--verbose",
    "--noverbose",
    "--syslog",
    "--nosyslog",
    "--use-syslog",
    "--nouse-syslog",
    "--watch-log-file",
    "--nowatch-log-file",
]


@pytest.mark.parametrize("flag", _BOOLEAN_CASES)
def test_argv_strips_extended_oslo_flags_boolean(flag: str) -> None:
    """Each documented boolean oslo.log flag is stripped as a single token."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv([flag, "upgrade", "head"])

    assert result == ["upgrade", "head"], (
        f"Expected ['upgrade', 'head'] after stripping {flag!r}, got {result!r}"
    )


def test_argv_extended_combined() -> None:
    """A realistic combined invocation (config + log flags) is fully stripped."""
    from octavia_loxilb_driver.cmd.db_manage import _filter_oslo_argv

    result = _filter_oslo_argv(
        [
            "--config-file",
            "/etc/octavia/octavia.conf",
            "--log-file=/var/log/octavia/loxilb-db.log",
            "--debug",
            "--log-dir",
            "/var/log/octavia/",
            "upgrade",
            "head",
        ]
    )

    assert result == ["upgrade", "head"], (
        f"Expected ['upgrade', 'head'] from combined-flag invocation, got {result!r}"
    )


def test_script_location_is_absolute() -> None:
    """``SCRIPT_LOCATION`` (the constant ``db_manage`` will reuse) is absolute.

    Verifies the source constant exported by ``octavia_loxilb_driver.db.check``
    is an absolute path. This is what ``db_manage.py`` must import and pass to
    ``alembic_cfg.set_main_option('script_location', ...)`` to satisfy WR-03.
    """
    from octavia_loxilb_driver.db.check import SCRIPT_LOCATION

    assert os.path.isabs(SCRIPT_LOCATION), (
        f"SCRIPT_LOCATION must be absolute, got: {SCRIPT_LOCATION!r}"
    )
