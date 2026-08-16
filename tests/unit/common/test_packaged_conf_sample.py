"""CI guard for the sample config the wheel now ships.

Quick task 260811-n4h added ``octavia_loxilb_driver/etc/octavia.conf.sample`` to
``[tool.setuptools.package-data]``, so the file is distributed to operators and
``README.md`` points at it. Before that it shipped in no artifact at all, which is
why it had rotted badly. These tests keep it honest:

  - T1: every key in the ``[loxilb]`` section is an option the driver actually
    registers (``octavia_loxilb_driver.common.config.list_opts``). oslo.config
    silently IGNORES unknown keys, so a stale key looks configured but does nothing.
  - T2: the file has no duplicate options - ``configparser`` (strict=True by
    default) raises ``DuplicateOptionError`` while parsing, so simply parsing the
    file IS the assertion. The old sample defined ``auth_type`` twice inside
    ``[loxilb]`` (``none`` then ``password``) and INI last-wins hid it.
  - T3: ``[driver_agent] enabled_provider_agents`` does not contain ``loxilb``.
    The driver registers only an ``octavia.api.drivers`` entry point; listing it
    as a provider agent makes octavia-driver-agent fail to load.
  - T4: no line carries a trailing inline ``#`` comment. oslo.config does NOT
    strip them - ``nat_mode = FULLNAT  # note`` is read as the literal value
    ``FULLNAT  # note`` and aborts startup with ``ConfigFileValueError`` on any
    choice-validated option.
"""

import configparser
import pathlib
import re
import unittest

import octavia_loxilb_driver
from octavia_loxilb_driver.common.config import list_opts

SAMPLE_PATH = (
    pathlib.Path(octavia_loxilb_driver.__file__).parent / "etc" / "octavia.conf.sample"
)

# A key = value line whose value is followed by whitespace and a '#'.
TRAILING_INLINE_COMMENT = re.compile(r"^\s*[A-Za-z_][A-Za-z_0-9]*\s*=\s*\S.*\s#")

# configparser folds a real ``[DEFAULT]`` section into every other section, which
# would make ``parser["loxilb"]`` report octavia's DEFAULT keys as loxilb keys.
# Renaming the default section keeps ``[DEFAULT]`` an ordinary section.
_NO_DEFAULT_SECTION = "__no_default_section__"


def _parse_sample() -> configparser.ConfigParser:
    """Parse the shipped sample the way oslo.config sees it (raw values).

    ``inline_comment_prefixes`` is left at its default of ``None`` on purpose: a
    trailing ``# ...`` must stay part of the value, because that is exactly what
    oslo.config does. ``interpolation=None`` keeps ``%`` in passwords literal.
    """
    parser = configparser.ConfigParser(
        interpolation=None,
        default_section=_NO_DEFAULT_SECTION,
    )
    # strict=True (the default) => DuplicateOptionError / DuplicateSectionError.
    parser.read_string(SAMPLE_PATH.read_text(), source=str(SAMPLE_PATH))
    return parser


class TestPackagedConfSample(unittest.TestCase):
    """The sample config the wheel distributes must be safe to copy verbatim."""

    def test_sample_is_present_in_the_installed_package(self):
        self.assertTrue(
            SAMPLE_PATH.is_file(),
            f"packaged sample config missing at {SAMPLE_PATH}",
        )

    def test_sample_parses_without_duplicate_options(self):
        # T2: parsing IS the assertion - configparser is strict by default and
        # raises DuplicateOptionError on a repeated key within a section.
        _parse_sample()

    def test_loxilb_keys_are_all_registered_options(self):
        registered = {opt.name for _group, opts in list_opts() for opt in opts}
        self.assertIn("deployment_topology", registered)  # sanity: list_opts works

        parser = _parse_sample()
        self.assertIn("loxilb", parser.sections())

        unknown = sorted(set(parser["loxilb"]) - registered)
        self.assertEqual(
            [],
            unknown,
            "these [loxilb] keys are not registered options and are silently "
            f"ignored by oslo.config: {unknown}",
        )

    def test_loxilb_is_not_registered_as_a_provider_agent(self):
        parser = _parse_sample()
        if not parser.has_option("driver_agent", "enabled_provider_agents"):
            return
        agents = [
            a.strip()
            for a in parser.get("driver_agent", "enabled_provider_agents").split(",")
        ]
        self.assertNotIn(
            "loxilb",
            agents,
            "the LoxiLB driver ships no octavia.driver_agent.provider_agents entry "
            "point; listing it breaks octavia-driver-agent",
        )

    def test_no_trailing_inline_comments(self):
        offenders = [
            f"{SAMPLE_PATH.name}:{lineno}: {line.rstrip()}"
            for lineno, line in enumerate(SAMPLE_PATH.read_text().splitlines(), start=1)
            if TRAILING_INLINE_COMMENT.search(line)
        ]
        self.assertEqual(
            [],
            offenders,
            "oslo.config does not strip trailing '#' comments; move each comment "
            "onto its own line:\n" + "\n".join(offenders),
        )


if __name__ == "__main__":
    unittest.main()
