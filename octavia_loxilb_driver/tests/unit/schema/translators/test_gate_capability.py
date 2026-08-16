"""D-02 capability gate tests (Plan 08-03 Task 1).

The pre-translation gate (``validate_loxilb_compatible``) must conditionalize the
two *in-progress* gap cases on the active LoxiLB version's ``supports_gap``
predicate (08-01 substrate), while leaving the scoped v1.x/v2 rejection cases
unconditional:

  - case 4 (Member.backup=True)              -> GAP-LX-012 (in-progress, gated)
  - case 5 (non-trivial Member.monitor_address) -> GAP-LX-013 (in-progress, gated)

A version whose adapter reports the gap *unsupported* (or an absent/None adapter,
fail-closed) must still raise ``UnsupportedOptionError`` — never a silent
downgrade (Security T-08-05). A version that advertises the gap must pass.

Cases 1/2/3/6/7/8/9b/10 (session-persistence / headers / l7 / TLS /
connection_limit / TLS-HELLO) are NOT merged gaps and stay unconditional — they
raise regardless of any supports_gap value.
"""
import unittest

import octavia_lib.api.drivers.exceptions as driver_exceptions

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.translators.gate import (
    validate_loxilb_compatible,
)


class _StubAdapter:
    """Minimal stand-in for a BaseVersionAdapter exposing supports_gap."""

    def __init__(self, supported):
        self._supported = set(supported)

    def supports_gap(self, gap_id):
        return gap_id in self._supported


def _lb_with_backup_member(backup=True):
    return LoadBalancer.from_octavia(
        {
            "loadbalancer_id": "lb-backup",
            "project_id": "proj-1",
            "vip_address": "10.0.0.5",
            "listeners": [
                {
                    "listener_id": "lst-1",
                    "project_id": "proj-1",
                    "protocol": "TCP",
                    "protocol_port": 80,
                    "connection_limit": -1,
                    "default_pool": {
                        "pool_id": "pool-1",
                        "project_id": "proj-1",
                        "protocol": "TCP",
                        "lb_algorithm": "ROUND_ROBIN",
                        "members": [
                            {
                                "member_id": "m-1",
                                "project_id": "proj-1",
                                "pool_id": "pool-1",
                                "address": "10.0.0.10",
                                "protocol_port": 8080,
                                "backup": backup,
                            }
                        ],
                    },
                }
            ],
        }
    )


def _lb_with_monitor_address(monitor_address="10.0.0.99"):
    return LoadBalancer.from_octavia(
        {
            "loadbalancer_id": "lb-monaddr",
            "project_id": "proj-1",
            "vip_address": "10.0.0.5",
            "listeners": [
                {
                    "listener_id": "lst-1",
                    "project_id": "proj-1",
                    "protocol": "TCP",
                    "protocol_port": 80,
                    "connection_limit": -1,
                    "default_pool": {
                        "pool_id": "pool-1",
                        "project_id": "proj-1",
                        "protocol": "TCP",
                        "lb_algorithm": "ROUND_ROBIN",
                        "members": [
                            {
                                "member_id": "m-1",
                                "project_id": "proj-1",
                                "pool_id": "pool-1",
                                "address": "10.0.0.10",
                                "protocol_port": 8080,
                                "monitor_address": monitor_address,
                            }
                        ],
                    },
                }
            ],
        }
    )


def _lb_with_terminated_https():
    """An unconditional reject (case 8 TERMINATED_HTTPS + TLS container)."""
    return LoadBalancer.from_octavia(
        {
            "loadbalancer_id": "lb-tls",
            "project_id": "proj-1",
            "vip_address": "10.0.0.5",
            "listeners": [
                {
                    "listener_id": "lst-1",
                    "project_id": "proj-1",
                    "protocol": "TERMINATED_HTTPS",
                    "protocol_port": 443,
                    "connection_limit": -1,
                    "default_tls_container_ref": "https://barbican/secret/abc",
                }
            ],
        }
    )


class TestCase4BackupConditional(unittest.TestCase):
    def test_backup_raises_when_gap_unsupported(self):
        adapter = _StubAdapter(set())  # GAP-LX-012 NOT supported
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_backup_member(True), adapter)

    def test_backup_passes_when_gap_supported(self):
        adapter = _StubAdapter({"GAP-LX-012"})
        # Must NOT raise — the active version honors backup members.
        self.assertIsNone(
            validate_loxilb_compatible(_lb_with_backup_member(True), adapter)
        )

    def test_backup_false_never_raises(self):
        adapter = _StubAdapter(set())
        self.assertIsNone(
            validate_loxilb_compatible(_lb_with_backup_member(False), adapter)
        )


class TestCase5MonitorAddressConditional(unittest.TestCase):
    def test_monitor_address_raises_when_gap_unsupported(self):
        adapter = _StubAdapter(set())  # GAP-LX-013 NOT supported
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_monitor_address(), adapter)

    def test_monitor_address_passes_when_gap_supported(self):
        adapter = _StubAdapter({"GAP-LX-013"})
        self.assertIsNone(
            validate_loxilb_compatible(_lb_with_monitor_address(), adapter)
        )


class TestFailClosedAbsentAdapter(unittest.TestCase):
    """Absent/None adapter => treat as supports_gap->False (cases 4/5 raise)."""

    def test_backup_fail_closed_no_adapter(self):
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_backup_member(True))

    def test_backup_fail_closed_none_adapter(self):
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_backup_member(True), None)

    def test_monitor_address_fail_closed_no_adapter(self):
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_monitor_address())


class TestUnconditionalCasesIgnoreSupportsGap(unittest.TestCase):
    """Scoped v1.x/v2 cases raise regardless of any supports_gap value."""

    def test_terminated_https_raises_even_with_all_gaps_supported(self):
        adapter = _StubAdapter(
            {"GAP-LX-008", "GAP-LX-012", "GAP-LX-013", "GAP-LX-099"}
        )
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_terminated_https(), adapter)

    def test_terminated_https_raises_with_no_adapter(self):
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            validate_loxilb_compatible(_lb_with_terminated_https())


if __name__ == "__main__":
    unittest.main()
