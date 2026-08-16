# octavia_loxilb_driver/cmd/db_manage.py
"""Console-script entry point for the LoxiLB DB migration management tool.

Mirrors the UX of 'octavia-db-manage' (the core Octavia DB CLI) but operates
exclusively on loxilb_* tables. The driver NEVER auto-upgrades — this CLI is
the only sanctioned path for schema changes (D-41).

Subcommands:
    upgrade [revision]  -- apply migrations up to revision (default: head)
    downgrade <revision> -- roll back to revision
    current             -- show current DB revision
    history             -- show revision history

Usage:
    octavia-loxilb-db-manage --config-file /etc/octavia/octavia.conf upgrade head
"""

import argparse
import sys

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.db.check import SCRIPT_LOCATION

CONF = cfg.CONF
LOG = logging.getLogger(__name__)

# oslo.config + oslo.log CLI flags that must be filtered from ``sys.argv``
# before argparse parses the LoxiLB subcommands. oslo.config does NOT mutate
# ``sys.argv`` when it consumes these flags (Gap D / CR-02 + WR-NEW-01 in
# 02-VERIFICATION.md), so argparse would otherwise see the operator-supplied
# value as an "invalid choice" for the required subcommand.
#
# Source attribution: the union of register_cli_opts in oslo_config.cfg and
# oslo_log.log.register_options as of oslo.config 8+ / oslo.log 4+ (matching
# the project's requirements.txt floor). Do not add any flag not in those
# documented surfaces.
#
# Value-taking flags accept a single value token (either as a separate
# argument ``--log-file PATH`` or as a single ``--log-file=PATH`` token).
_OSLO_FLAGS_WITH_VALUE = frozenset(
    {
        # oslo.config
        "--config-file",
        "--config-dir",
        # oslo.log
        "--log-file",
        "--log-config-append",
        "--log-dir",
        "--log-format",
        "--syslog-log-facility",
    }
)

# Boolean flags accept no value (single bare token). Each pair lists the
# affirmative and explicit-negation forms exposed by oslo.log.
_OSLO_BOOLEAN_FLAGS = frozenset(
    {
        # oslo.log debug/verbose toggles
        "--debug",
        "--nodebug",
        "--verbose",
        "--noverbose",
        # oslo.log syslog toggles
        "--syslog",
        "--nosyslog",
        "--use-syslog",
        "--nouse-syslog",
        # oslo.log file-watch toggle
        "--watch-log-file",
        "--nowatch-log-file",
    }
)


def _filter_oslo_argv(argv: list[str]) -> list[str]:
    """Strip oslo.config + oslo.log CLI flags so argparse only sees subcommands.

    Covers value-taking flags (``--config-file``, ``--config-dir``,
    ``--log-file``, ``--log-config-append``, ``--log-dir``, ``--log-format``,
    ``--syslog-log-facility``) in both spaced and ``=value`` forms, AND
    boolean flags (``--debug``/``--nodebug``, ``--verbose``/``--noverbose``,
    ``--syslog``/``--nosyslog``, ``--use-syslog``/``--nouse-syslog``,
    ``--watch-log-file``/``--nowatch-log-file``).

    Any other token (positional, custom flag, subcommand name) passes
    through unchanged so operator-supplied subcommand args (``upgrade``,
    ``head``, etc.) reach argparse intact.

    Args:
        argv: Argument list to filter (typically ``sys.argv[1:]``).

    Returns:
        A new list with oslo flags and their values removed.
    """
    filtered: list[str] = []
    skip_next = False
    for tok in argv:
        if skip_next:
            skip_next = False
            continue
        if tok in _OSLO_FLAGS_WITH_VALUE:
            # Drop the flag and skip its value token (separate-arg form).
            skip_next = True
            continue
        if tok in _OSLO_BOOLEAN_FLAGS:
            # Drop the bare boolean oslo flag (no value follows).
            continue
        if any(tok.startswith(flag + "=") for flag in _OSLO_FLAGS_WITH_VALUE):
            # Drop the single-token ``--flag=value`` form for any value-taking
            # oslo flag.
            continue
        filtered.append(tok)
    return filtered


def _oslo_only_argv(argv: list[str]) -> list[str]:
    """Return ONLY the oslo.config/oslo.log CLI flags (and their values) from argv.

    The inverse of :func:`_filter_oslo_argv`. ``octavia.common.service.prepare_service``
    forwards argv to oslo.config's argparse, which rejects unknown positionals
    (the ``upgrade`` / ``head`` subcommand tokens) with ``error: unrecognized
    arguments: upgrade head``. Passing only the oslo flags keeps ``--config-file``
    (and friends) while hiding the LoxiLB subcommand from oslo, so the documented
    invocation ``octavia-loxilb-db-manage --config-file ... upgrade head`` works.

    Args:
        argv: Argument list to filter (typically ``sys.argv[1:]``).

    Returns:
        A new list containing only the oslo flags and their value tokens.
    """
    keep: list[str] = []
    take_next = False
    for tok in argv:
        if take_next:
            keep.append(tok)
            take_next = False
            continue
        if tok in _OSLO_FLAGS_WITH_VALUE:
            keep.append(tok)
            take_next = True
            continue
        if tok in _OSLO_BOOLEAN_FLAGS:
            keep.append(tok)
            continue
        if any(tok.startswith(flag + "=") for flag in _OSLO_FLAGS_WITH_VALUE):
            keep.append(tok)
            continue
        # positional / subcommand / unknown token -> hidden from oslo
    return keep


def main() -> None:
    """Entry point for octavia-loxilb-db-manage."""
    # Lazy-import the Octavia bootstrap and the loxilb config module so this
    # file remains importable in environments without the Octavia server
    # package installed (e.g., unit-test workers that exercise
    # ``_filter_oslo_argv`` in isolation — ``octavia_loxilb_driver.common.config``
    # transitively imports ``octavia.common`` at module load). The console-script
    # invocation always runs on a host where Octavia is present.
    from octavia.common import service as octavia_service  # quarantined

    from octavia_loxilb_driver.common import config as loxilb_config

    # Load Octavia config (registers [database] connection, [loxilb] opts, logging).
    # prepare_service forwards argv to oslo.config's argparse, which rejects the
    # LoxiLB subcommand positionals ("upgrade"/"head") as "unrecognized arguments".
    # Pass only the oslo flags (--config-file etc.) so oslo never sees the
    # subcommand; the dedicated argparse parser below handles the subcommand.
    octavia_service.prepare_service([sys.argv[0], *_oslo_only_argv(sys.argv[1:])])
    loxilb_config.register_opts(CONF)

    # Build a dedicated argparse parser for the subcommands.
    parser = argparse.ArgumentParser(
        prog="octavia-loxilb-db-manage",
        description="Manage the LoxiLB driver DB schema (loxilb_* tables).",
    )
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    # upgrade [revision]
    upgrade_parser = subparsers.add_parser(
        "upgrade", help="Upgrade DB schema (default: head)"
    )
    upgrade_parser.add_argument(
        "revision",
        nargs="?",
        default="head",
        help="Target revision (default: head)",
    )

    # downgrade <revision>
    downgrade_parser = subparsers.add_parser(
        "downgrade", help="Downgrade DB schema to a specific revision"
    )
    downgrade_parser.add_argument(
        "revision",
        help="Target revision (e.g. '-1' or a specific rev id)",
    )

    # current
    subparsers.add_parser("current", help="Show current DB revision")

    # history
    subparsers.add_parser("history", help="Show revision history")

    # oslo.config does NOT strip ``sys.argv`` after consuming ``--config-file``
    # / ``--config-dir`` (CR-02 / Gap D). Filter those tokens out ourselves
    # before argparse sees them; otherwise the documented invocation
    # ``octavia-loxilb-db-manage --config-file /etc/octavia/octavia.conf upgrade head``
    # crashes with ``invalid choice: '/etc/octavia/octavia.conf'``.
    #
    # WR-W5-04: capture unknown argv tokens after oslo-flag filtering and
    # log a warning so operator typos (e.g. ``--bogus-flag``) surface in
    # journalctl instead of being silently consumed by parse_known_args.
    # We keep parse_known_args (rather than parse_args) because legitimate
    # oslo passthrough could still occur — but we now warn loudly.
    args, unknown = parser.parse_known_args(_filter_oslo_argv(sys.argv[1:]))
    if unknown:
        LOG.warning(
            "loxilb:Ignoring unrecognised CLI arguments: %s", unknown
        )

    # Build the Alembic config programmatically — no alembic.ini lookup needed.
    # Use the absolute SCRIPT_LOCATION exported by db.check so the path is
    # stable regardless of the process working directory (WR-03 / Gap D).
    alembic_cfg = AlembicConfig()
    alembic_cfg.set_main_option("script_location", SCRIPT_LOCATION)
    alembic_cfg.set_main_option("sqlalchemy.url", CONF.database.connection)
    alembic_cfg.set_main_option("version_table", "loxilb_alembic_version")

    if args.subcommand == "upgrade":
        LOG.info(
            "loxilb:Running DB upgrade to revision %s", args.revision
        )
        alembic_command.upgrade(alembic_cfg, args.revision)
    elif args.subcommand == "downgrade":
        LOG.info(
            "loxilb:Running DB downgrade to revision %s", args.revision
        )
        alembic_command.downgrade(alembic_cfg, args.revision)
    elif args.subcommand == "current":
        alembic_command.current(alembic_cfg)
    elif args.subcommand == "history":
        alembic_command.history(alembic_cfg)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
