"""VIP mode mapping unit tests — Phase 4 plan 02 (Wave 1).

Covers:
- Task 1: vip_mode→bgp flag + _make_service_name in sub-drivers (VIP-01, VIP-02, D-01, D-05)
- Task 2: get_supported_flavor_metadata / validate_flavor in provider_driver (D-01, D-03)
"""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers shared across test classes
# ---------------------------------------------------------------------------


def _make_config(vip_mode="l2_aap", deployment_topology="external"):
    """Build a minimal config-like object for driver __init__."""
    cfg = SimpleNamespace(
        vip_mode=vip_mode,
        deployment_topology=deployment_topology,
    )
    return cfg


def _make_loadbalancer(project_id="proj-abc", lb_id="lb-123", vip="10.0.0.1"):
    """Return a dict loadbalancer object."""
    return {
        "loadbalancer_id": lb_id,
        "id": lb_id,
        "project_id": project_id,
        "vip_address": vip,
        "listeners": [],
    }


def _make_resource_mapper(project_id="proj-abc", lb_id="lb-123", vip="10.0.0.1"):
    """Build a mock resource_mapper whose loadbalancer_to_loxilb returns a minimal lb_data."""
    mapper = MagicMock()
    mapper.id_mapping_cache = {
        "octavia_to_loxilb": {},
        "loxilb_to_octavia": {},
        "resource_metadata": {},
        "_lock": __import__("threading").RLock(),
    }
    mapper.loadbalancer_to_loxilb.return_value = {
        "serviceArguments": {
            "externalIP": vip,
            "port": 80,
            "protocol": "tcp",
        }
    }
    return mapper


# ---------------------------------------------------------------------------
# Task 1 tests — vip_mode + naming in loadbalancer_driver
# ---------------------------------------------------------------------------


class TestVipModeMapping(unittest.TestCase):
    """Tests for VIP-01, VIP-02, D-01, D-05 behaviors in loadbalancer_driver.create."""

    def setUp(self):
        from octavia_loxilb_driver.common.exceptions import (
            LoxiLBResourceNotFoundException,
        )

        self.project_id = "proj-abc"
        self.lb_id = "lb-123"
        self.vip = "10.0.0.1"
        self.mapper = _make_resource_mapper(self.project_id, self.lb_id, self.vip)
        self.api_client = MagicMock()
        # Make get_loadbalancer raise LoxiLBResourceNotFoundException so the
        # create path (not update) is followed inside loadbalancer_driver.create
        self.api_client.get_loadbalancer.side_effect = LoxiLBResourceNotFoundException(
            resource_type="loadbalancer", resource_id="lb-123"
        )

    # --- VIP-01: bgp=True when vip_mode='bgp' ---

    def test_bgp_sets_flag(self):
        """VIP-01: vip_mode='bgp' sets serviceArguments['bgp'] == True."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import LoadBalancerDriver

        config = _make_config(vip_mode="bgp")
        driver = LoadBalancerDriver(self.api_client, self.mapper, config)

        lb = _make_loadbalancer(self.project_id, self.lb_id, self.vip)
        lb["listeners"] = [{"id": "lst-1", "protocol": "HTTP", "protocol_port": 80}]

        driver.create(lb)

        # Capture what was passed to create_loadbalancer
        call_args = self.api_client.create_loadbalancer.call_args
        self.assertIsNotNone(call_args, "create_loadbalancer was not called")
        lb_data_sent = call_args[0][0]
        service_args = lb_data_sent["serviceArguments"]
        self.assertIn("bgp", service_args, "serviceArguments must have 'bgp' key")
        self.assertTrue(service_args["bgp"], "bgp flag must be True for vip_mode='bgp'")

    # --- VIP-02: bgp=False when vip_mode='l2_aap' ---

    def test_l2_aap_sets_flag(self):
        """VIP-02: vip_mode='l2_aap' sets serviceArguments['bgp'] == False."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import LoadBalancerDriver

        config = _make_config(vip_mode="l2_aap")
        driver = LoadBalancerDriver(self.api_client, self.mapper, config)

        lb = _make_loadbalancer(self.project_id, self.lb_id, self.vip)
        lb["listeners"] = [{"id": "lst-1", "protocol": "HTTP", "protocol_port": 80}]

        driver.create(lb)

        call_args = self.api_client.create_loadbalancer.call_args
        self.assertIsNotNone(call_args, "create_loadbalancer was not called")
        lb_data_sent = call_args[0][0]
        service_args = lb_data_sent["serviceArguments"]
        self.assertIn("bgp", service_args, "serviceArguments must have 'bgp' key")
        self.assertFalse(service_args["bgp"], "bgp flag must be False for vip_mode='l2_aap'")

    # --- D-01: flavor_metadata overrides global config ---

    def test_flavor_override_bgp(self):
        """D-01: flavor_metadata={'vip_mode':'bgp'} overrides CONF.loxilb.vip_mode='l2_aap'."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import LoadBalancerDriver

        config = _make_config(vip_mode="l2_aap")
        driver = LoadBalancerDriver(self.api_client, self.mapper, config)

        lb = _make_loadbalancer(self.project_id, self.lb_id, self.vip)
        lb["flavor"] = {"vip_mode": "bgp"}
        lb["listeners"] = [{"id": "lst-1", "protocol": "HTTP", "protocol_port": 80}]

        driver.create(lb)

        call_args = self.api_client.create_loadbalancer.call_args
        self.assertIsNotNone(call_args)
        lb_data_sent = call_args[0][0]
        service_args = lb_data_sent["serviceArguments"]
        self.assertTrue(
            service_args.get("bgp"),
            "flavor override vip_mode='bgp' must set serviceArguments['bgp']=True "
            "even when CONF.loxilb.vip_mode='l2_aap'",
        )

    # --- D-05: serviceArguments.name = 'loxilb_{project_id}_{lb_id}' ---

    def test_name_encoding(self):
        """D-05: serviceArguments.name == 'loxilb_{project_id}_{lb_id}'."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import LoadBalancerDriver

        config = _make_config(vip_mode="l2_aap")
        driver = LoadBalancerDriver(self.api_client, self.mapper, config)

        lb = _make_loadbalancer(self.project_id, self.lb_id, self.vip)
        lb["listeners"] = [{"id": "lst-1", "protocol": "HTTP", "protocol_port": 80}]

        driver.create(lb)

        call_args = self.api_client.create_loadbalancer.call_args
        self.assertIsNotNone(call_args)
        lb_data_sent = call_args[0][0]
        service_args = lb_data_sent["serviceArguments"]
        expected_name = f"loxilb_{self.project_id}_{self.lb_id}"
        self.assertEqual(
            service_args.get("name"),
            expected_name,
            f"serviceArguments.name must be '{expected_name}', got {service_args.get('name')}",
        )

    # --- _resolve_vip_mode helper tests ---

    def test_resolve_vip_mode_default_path(self):
        """_resolve_vip_mode(config, None) returns config.vip_mode."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import _resolve_vip_mode

        config = _make_config(vip_mode="l2_aap")
        result = _resolve_vip_mode(config, None)
        self.assertEqual(result, "l2_aap")

    def test_resolve_vip_mode_flavor_override(self):
        """_resolve_vip_mode(config, {'vip_mode': 'bgp'}) returns 'bgp' regardless of config."""
        from octavia_loxilb_driver.driver.loadbalancer_driver import _resolve_vip_mode

        config = _make_config(vip_mode="l2_aap")
        result = _resolve_vip_mode(config, {"vip_mode": "bgp"})
        self.assertEqual(result, "bgp")

    # --- EXT-04 collision tests belong in Plan 04-03 (ExternalClusterStrategy.bootstrap) ---
    # These stubs are retained from Wave-0 skeleton but excluded from this plan's scope.

    def test_collision_raises(self):
        """EXT-04 cross-tenant VIP collision guard — tested in Plan 04-03 (strategy tier)."""
        # This test belongs in Plan 04-03 / ExternalClusterStrategy unit tests.
        # It is not tested here per RESEARCH.md Architectural Responsibility Map.
        self.skipTest(
            "EXT-04 collision detection lives in ExternalClusterStrategy.bootstrap() (Plan 04-03). "
            "Not in sub-driver tier per Architectural Responsibility Map."
        )

    def test_collision_same_project_no_raise(self):
        """EXT-04 same-project no-raise — tested in Plan 04-03 (strategy tier)."""
        self.skipTest(
            "EXT-04 collision detection lives in ExternalClusterStrategy.bootstrap() (Plan 04-03)."
        )

    def test_collision_no_row_no_raise(self):
        """EXT-04 no-row no-raise — tested in Plan 04-03 (strategy tier)."""
        self.skipTest(
            "EXT-04 collision detection lives in ExternalClusterStrategy.bootstrap() (Plan 04-03)."
        )


# ---------------------------------------------------------------------------
# Task 1 smoke test — _make_service_name called in all five sub-drivers
# ---------------------------------------------------------------------------


class TestSubDriverNaming(unittest.TestCase):
    """Smoke tests confirming _make_service_name is imported + used in each sub-driver."""

    def test_loadbalancer_driver_imports_make_service_name(self):
        """loadbalancer_driver.py must import _make_service_name from common.utils."""
        import inspect

        import octavia_loxilb_driver.driver.loadbalancer_driver as mod
        src = inspect.getsource(mod)
        self.assertIn("_make_service_name", src)

    def test_listener_driver_imports_make_service_name(self):
        """listener_driver.py must call _make_service_name."""
        import inspect

        import octavia_loxilb_driver.driver.listener_driver as mod
        src = inspect.getsource(mod)
        self.assertIn("_make_service_name", src)

    def test_pool_driver_imports_make_service_name(self):
        """pool_driver.py must call _make_service_name."""
        import inspect

        import octavia_loxilb_driver.driver.pool_driver as mod
        src = inspect.getsource(mod)
        self.assertIn("_make_service_name", src)

    def test_member_driver_imports_make_service_name(self):
        """member_driver.py must call _make_service_name."""
        import inspect

        import octavia_loxilb_driver.driver.member_driver as mod
        src = inspect.getsource(mod)
        self.assertIn("_make_service_name", src)

    def test_healthmonitor_driver_imports_make_service_name(self):
        """healthmonitor_driver.py must call _make_service_name."""
        import inspect

        import octavia_loxilb_driver.driver.healthmonitor_driver as mod
        src = inspect.getsource(mod)
        self.assertIn("_make_service_name", src)


# ---------------------------------------------------------------------------
# Task 2 tests — get_supported_flavor_metadata / validate_flavor (D-01, D-03)
# ---------------------------------------------------------------------------


class TestFlavorMetadata(unittest.TestCase):
    """Tests for provider_driver.get_supported_flavor_metadata and validate_flavor."""

    def _make_driver(self):
        """Instantiate LoxiLBProviderDriver bypassing __init__ heavy-lifting."""
        from octavia_loxilb_driver.driver.provider_driver import LoxiLBProviderDriver
        driver = object.__new__(LoxiLBProviderDriver)
        # Minimal attribute the methods need
        driver.metrics = MagicMock()
        return driver

    def test_flavor_metadata_returns_vip_mode(self):
        """get_supported_flavor_metadata() must return {'vip_mode': <description str>}.

        Octavia's provider contract requires a flat name->description-string
        mapping; the description value MUST be a plain string (a nested
        type/enum dict makes octavia-api return HTTP 400). The valid values are
        documented inline in the description string and enforced by
        validate_flavor.
        """
        driver = self._make_driver()
        meta = driver.get_supported_flavor_metadata()
        self.assertIn("vip_mode", meta, f"'vip_mode' missing from flavor metadata: {meta}")
        vip_desc = meta["vip_mode"]
        self.assertIsInstance(
            vip_desc, str, f"vip_mode description must be a string, got {type(vip_desc)}"
        )
        self.assertIn("bgp", vip_desc)
        self.assertIn("l2_aap", vip_desc)
        # GATE-05: octavia-tempest expected_flavor_capability is an oslo DictOpt
        # parsed as name:description split on commas. A comma in the description
        # makes the gate's tempest.conf unparseable, so the description MUST stay
        # comma-free (live-confirmed 2026-06-01).
        self.assertNotIn(",", vip_desc)

    def test_validate_flavor_empty_ok(self):
        """validate_flavor({}) must NOT raise."""
        driver = self._make_driver()
        try:
            driver.validate_flavor({})
        except Exception as exc:
            self.fail(f"validate_flavor({{}}) raised unexpectedly: {exc}")

    def test_validate_flavor_bgp_ok(self):
        """validate_flavor({'vip_mode': 'bgp'}) must NOT raise (no D-03 conflict)."""
        driver = self._make_driver()
        # Patch CONF so deployment_topology != 'external', bypassing the D-03 conflict
        # check.  D-03 is tested separately in test_validate_flavor_d03_conflict_raises.
        mock_loxilb_conf = SimpleNamespace(
            deployment_topology="amphora_style",
            vip_mode="bgp",
        )
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=mock_loxilb_conf,
        ):
            try:
                driver.validate_flavor({"vip_mode": "bgp"})
            except Exception as exc:
                self.fail(
                    f"validate_flavor({{'vip_mode':'bgp'}}) raised unexpectedly: {exc}"
                )

    def test_validate_flavor_l2_aap_ok(self):
        """validate_flavor({'vip_mode': 'l2_aap'}) must NOT raise (no D-03 conflict)."""
        driver = self._make_driver()
        mock_loxilb_conf = SimpleNamespace(
            deployment_topology="external",
            vip_mode="l2_aap",
        )
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=mock_loxilb_conf,
        ):
            try:
                driver.validate_flavor({"vip_mode": "l2_aap"})
            except Exception as exc:
                self.fail(
                    f"validate_flavor({{'vip_mode':'l2_aap'}}) raised unexpectedly: {exc}"
                )

    def test_validate_flavor_invalid_raises(self):
        """validate_flavor({'vip_mode': 'invalid'}) must raise UnsupportedOptionError."""
        import octavia_lib.api.drivers.exceptions as driver_exceptions
        driver = self._make_driver()
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_flavor({"vip_mode": "invalid"})

    def test_validate_flavor_extra_key_raises(self):
        """validate_flavor({'vip_mode': 'bgp', 'extra_key': 'x'}) must raise for extra_key."""
        import octavia_lib.api.drivers.exceptions as driver_exceptions
        driver = self._make_driver()
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_flavor({"vip_mode": "bgp", "extra_key": "x"})

    def test_validate_flavor_d03_conflict_raises(self):
        """D-03: vip_mode conflicts with operator-configured external cluster mode raises."""
        import octavia_lib.api.drivers.exceptions as driver_exceptions

        driver = self._make_driver()

        # Patch CONF.loxilb so we control deployment_topology and vip_mode
        mock_loxilb_conf = SimpleNamespace(
            deployment_topology="external",
            vip_mode="l2_aap",
        )
        with patch(
            "octavia_loxilb_driver.driver.provider_driver.CONF",
            loxilb=mock_loxilb_conf,
        ), self.assertRaises(driver_exceptions.UnsupportedOptionError):
            driver.validate_flavor({"vip_mode": "bgp"})
