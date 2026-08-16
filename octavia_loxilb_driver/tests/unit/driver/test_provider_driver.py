"""Provider-contract unit tests — Phase 9 plan 02 (Wave 1), HA-AS-01.

Covers Task 1 of 09-02:
- loadbalancer_topology flavor key in get_supported_flavor_metadata
- loadbalancer_topology enum validation in validate_flavor (SINGLE / ACTIVE_STANDBY;
  ACTIVE_ACTIVE deferred -> rejected)
- AZ-metadata contract: get_supported_availability_zone_metadata (D-09)
- validate_availability_zone (reject unknown keys; empty/None valid)

These tests deliberately do NOT instantiate the driver's heavy __init__ (RPC/DB/
config I/O). They build the object via ``object.__new__`` and call the pure
provider-contract methods directly, mirroring TestFlavorMetadata in
test_vip_mode_mapping.py.
"""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import octavia_lib.api.drivers.exceptions as driver_exceptions


def _make_driver():
    """Instantiate LoxiLBProviderDriver bypassing __init__ heavy-lifting."""
    from octavia_loxilb_driver.driver.provider_driver import LoxiLBProviderDriver

    driver = object.__new__(LoxiLBProviderDriver)
    driver.metrics = MagicMock()
    return driver


def _amphora_conf():
    """A CONF.loxilb stub that bypasses the D-03 external-conflict branch."""
    return SimpleNamespace(
        deployment_topology="amphora_style",
        vip_mode="bgp",
        default_topology="SINGLE",
    )


# ---------------------------------------------------------------------------
# get_supported_flavor_metadata — loadbalancer_topology key (HA-AS-01)
# ---------------------------------------------------------------------------


class TestFlavorMetadataTopology(unittest.TestCase):
    """loadbalancer_topology advertised alongside vip_mode, comma-free string."""

    def test_metadata_advertises_loadbalancer_topology(self):
        driver = _make_driver()
        meta = driver.get_supported_flavor_metadata()
        self.assertIn("vip_mode", meta)
        self.assertIn(
            "loadbalancer_topology",
            meta,
            f"'loadbalancer_topology' missing from flavor metadata: {meta}",
        )

    def test_topology_value_is_comma_free_string(self):
        """Comma-free lesson: the VALUE is a plain string with no comma and no
        embedded JSON/dict (Phase-6 HTTP-400 + GATE-05 DictOpt split lesson)."""
        driver = _make_driver()
        meta = driver.get_supported_flavor_metadata()
        value = meta["loadbalancer_topology"]
        self.assertIsInstance(
            value,
            str,
            f"loadbalancer_topology value must be a string, got {type(value)}",
        )
        self.assertNotIn(
            ",", value, "loadbalancer_topology description must be comma-free"
        )
        # No embedded JSON-schema dict markers.
        self.assertNotIn("{", value)
        self.assertNotIn("type", value.lower().split())


# ---------------------------------------------------------------------------
# validate_flavor — loadbalancer_topology enum (T-09-03)
# ---------------------------------------------------------------------------


class TestValidateFlavorTopology(unittest.TestCase):
    """SINGLE / ACTIVE_STANDBY accepted; ACTIVE_ACTIVE + bogus rejected."""

    def test_active_standby_ok(self):
        driver = _make_driver()
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=_amphora_conf(),
        ):
            driver.validate_flavor({"loadbalancer_topology": "ACTIVE_STANDBY"})

    def test_single_ok(self):
        driver = _make_driver()
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=_amphora_conf(),
        ):
            driver.validate_flavor({"loadbalancer_topology": "SINGLE"})

    def test_active_active_rejected(self):
        """ACTIVE_ACTIVE deferred — NOT accepted (D-deferred)."""
        driver = _make_driver()
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=_amphora_conf(),
        ), self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_flavor({"loadbalancer_topology": "ACTIVE_ACTIVE"})

    def test_bogus_key_rejected(self):
        """Unknown key rejected via the widened set-difference allowlist."""
        driver = _make_driver()
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=_amphora_conf(),
        ), self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_flavor({"bogus_key": "x"})

    def test_vip_mode_and_topology_coexist(self):
        """Both keys present together must NOT raise."""
        driver = _make_driver()
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=_amphora_conf(),
        ):
            driver.validate_flavor(
                {"vip_mode": "bgp", "loadbalancer_topology": "ACTIVE_STANDBY"}
            )


# ---------------------------------------------------------------------------
# AZ metadata contract — D-09 (opt-in, never required)
# ---------------------------------------------------------------------------


class TestAvailabilityZoneMetadata(unittest.TestCase):
    """get_supported_availability_zone_metadata + validate_availability_zone (D-09)."""

    def test_az_metadata_advertises_keys(self):
        driver = _make_driver()
        meta = driver.get_supported_availability_zone_metadata()
        for key in ("compute_zone", "management_network", "valid_vip_networks"):
            self.assertIn(key, meta, f"'{key}' missing from AZ metadata: {meta}")
            self.assertIsInstance(meta[key], str, f"{key} value must be a string")
            self.assertNotIn(",", meta[key], f"{key} description must be comma-free")

    def test_validate_az_empty_ok(self):
        driver = _make_driver()
        driver.validate_availability_zone({})

    def test_validate_az_none_ok(self):
        driver = _make_driver()
        driver.validate_availability_zone(None)

    def test_validate_az_known_keys_ok(self):
        driver = _make_driver()
        driver.validate_availability_zone(
            {"compute_zone": "az1", "management_network": "net-1"}
        )

    def test_validate_az_bogus_rejected(self):
        driver = _make_driver()
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_availability_zone({"bogus": "x"})


if __name__ == "__main__":
    unittest.main()
