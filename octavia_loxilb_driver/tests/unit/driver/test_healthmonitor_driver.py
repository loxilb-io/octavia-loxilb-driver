"""Unit tests for Endpoint-based Health Monitor driver (Plan 04-09: B3 closure).

Crash site B3 closed in Plan 04-09: HealthMonitorDriver no longer touches the
legacy in-memory mapping dict. These tests pass a real in-memory SQLite
``ResourceMappingStore`` as the ``resource_mapper`` and assert mapping state
directly via ``store.get_by_octavia_id``.
"""

import unittest
from unittest import mock

import octavia_lib.api.drivers.exceptions as driver_exceptions
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.common import constants
from octavia_loxilb_driver.db.models import Base, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver import healthmonitor_driver


class MockHealthMonitor:
    """Mock health monitor object for testing."""

    def __init__(self, **kwargs):
        self.id = kwargs.get('id', 'healthmonitor-12345')
        self.type = kwargs.get('type', 'HTTP')
        self.delay = kwargs.get('delay', 5)
        self.timeout = kwargs.get('timeout', 3)
        self.max_retries = kwargs.get('max_retries', 3)
        self.max_retries_down = kwargs.get('max_retries_down', 3)
        self.admin_state_up = kwargs.get('admin_state_up', True)
        self.pool_id = kwargs.get('pool_id', 'pool-abcdef')
        self.project_id = kwargs.get('project_id', 'proj-1')
        self.name = kwargs.get('name', 'test-healthmonitor')
        self.http_method = kwargs.get('http_method', 'GET')
        self.url_path = kwargs.get('url_path', '/health')
        self.expected_codes = kwargs.get('expected_codes', '200')


class TestHealthMonitorDriver(unittest.TestCase):
    """Test Health Monitor driver functionality against a real SQLite store."""

    def setUp(self):
        """Set up test fixtures with a real in-memory SQLite store."""
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.store = ResourceMappingStore(session_factory=self.Session)

        self.config = mock.MagicMock()
        self.api_client = mock.MagicMock()
        # ARCH-02/EXT-01: the store IS the resource_mapper now.
        self.resource_mapper = self.store

        self.driver = healthmonitor_driver.HealthMonitorDriver(
            self.api_client, self.resource_mapper, self.config
        )

        self.sample_healthmonitor = MockHealthMonitor()
        self.hm_id = 'healthmonitor-12345'

    def tearDown(self):
        self.engine.dispose()

    def _insert(self, octavia_id, service_name, resource_type="healthmonitor"):
        """Directly seed a mapping row in the store."""
        session = self.Session()
        try:
            session.add(
                LoxiLBResourceMapping(
                    octavia_id=octavia_id,
                    project_id="proj-1",
                    octavia_resource_type=resource_type,
                    service_name=service_name,
                )
            )
            session.commit()
        finally:
            session.close()

    # ------------------------------------------------------------------ create

    def test_create_healthmonitor_success(self):
        """create() persists a HM mapping row resolvable by get_by_octavia_id."""
        result = self.driver.create(self.sample_healthmonitor)

        self.assertEqual(result['id'], self.hm_id)
        self.assertEqual(result['operating_status'], 'ONLINE')
        self.assertEqual(result['provisioning_status'], 'ACTIVE')

        # Mapping persisted with a non-None service_name.
        self.assertIsNotNone(self.store.get_by_octavia_id(self.hm_id))

    def test_create_healthmonitor_with_validation_error(self):
        """create() with an unsupported type raises UnsupportedOptionError."""
        invalid_hm = MockHealthMonitor(type='INVALID_TYPE')

        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver.create(invalid_hm)

    def test_create_no_resource_mapper_raises(self):
        """create() with a None resource_mapper raises a config exception (ARCH-02)."""
        from octavia_loxilb_driver.common import exceptions as loxilb_exc

        driver = healthmonitor_driver.HealthMonitorDriver(
            self.api_client, None, self.config
        )
        with self.assertRaises(loxilb_exc.LoxiLBConfigurationException):
            driver.create(self.sample_healthmonitor)

    # ------------------------------------------------------------------ update

    def test_update_healthmonitor_success(self):
        """update() keeps the mapping row alive."""
        self.driver.create(self.sample_healthmonitor)

        result = self.driver.update(self.sample_healthmonitor, {'delay': 6})

        self.assertEqual(result['id'], self.hm_id)
        self.assertEqual(result['operating_status'], 'ONLINE')
        self.assertIsNotNone(self.store.get_by_octavia_id(self.hm_id))

    def test_update_healthmonitor_not_found(self):
        """update() on a missing HM mapping raises DriverError."""
        with self.assertRaises(driver_exceptions.DriverError):
            self.driver.update(self.sample_healthmonitor, {'delay': 6})

    def test_update_is_idempotent_no_integrity_error(self):
        """M1: calling update() twice does not propagate IntegrityError."""
        self.driver.create(self.sample_healthmonitor)

        # First update — mapping exists; second update — must not raise.
        self.driver.update(self.sample_healthmonitor, {'delay': 6})
        try:
            self.driver.update(self.sample_healthmonitor, {'delay': 7})
        except IntegrityError:
            self.fail("update() must swallow IntegrityError on re-insert (M1)")

        self.assertIsNotNone(self.store.get_by_octavia_id(self.hm_id))

    # ------------------------------------------------------------------ delete

    def test_delete_healthmonitor_success(self):
        """delete() removes the HM mapping row."""
        self.driver.create(self.sample_healthmonitor)

        result = self.driver.delete(self.sample_healthmonitor)

        self.assertEqual(result['id'], self.hm_id)
        self.assertEqual(result['operating_status'], 'OFFLINE')
        self.assertEqual(result['provisioning_status'], 'DELETED')
        self.assertIsNone(self.store.get_by_octavia_id(self.hm_id))

    def test_delete_healthmonitor_not_found(self):
        """delete() is idempotent when no mapping exists."""
        result = self.driver.delete(self.sample_healthmonitor)

        self.assertEqual(result['provisioning_status'], 'DELETED')

    # --------------------------------------------------------------------- get

    def test_get_healthmonitor_success(self):
        """get() returns a dict (no AttributeError) when a mapping row exists."""
        self._insert(self.hm_id, "loxilb_proj-1_pool-abcdef_healthmonitor")

        result = self.driver.get(self.hm_id)

        self.assertEqual(result['id'], self.hm_id)
        self.assertEqual(result['provisioning_status'], 'ACTIVE')

    def test_get_healthmonitor_not_found(self):
        """get() raises DriverError when no mapping row exists."""
        with self.assertRaises(driver_exceptions.DriverError):
            self.driver.get('nonexistent-healthmonitor')

    def test_get_all_healthmonitors_empty(self):
        """get_all() returns an empty list (L1: store has no per-type enum)."""
        self.assertEqual(self.driver.get_all(), [])

    def test_get_all_healthmonitors_no_crash_with_rows(self):
        """get_all() does not crash even when HM rows exist (L1: returns [])."""
        self._insert("hm-1", "loxilb_p_l_healthmonitor")
        self.assertEqual(self.driver.get_all(), [])

    # ---------------------------------------------------------------- get_stats

    def test_get_stats_not_supported(self):
        """get_stats raises UnsupportedOptionError."""
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver.get_stats(self.hm_id)

    # ---------------------------------------------------------------- validate

    def test_validate_healthmonitor_success(self):
        """_validate_healthmonitor passes a valid HM."""
        self.driver._validate_healthmonitor(self.sample_healthmonitor)

    def test_validate_healthmonitor_unsupported_type(self):
        """_validate_healthmonitor flags an unsupported type."""
        invalid_hm = MockHealthMonitor(type='INVALID_TYPE')
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver._validate_healthmonitor(invalid_hm)

    def test_validate_healthmonitor_delay_too_small(self):
        """_validate_healthmonitor flags delay < 1."""
        invalid_hm = MockHealthMonitor(delay=0)
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver._validate_healthmonitor(invalid_hm)

    def test_validate_healthmonitor_timeout_ge_delay_accepted(self):
        """Bug #26: timeout >= delay is ACCEPTED (not rejected).

        Octavia/the tempest gate accept timeout <= delay, so the driver must
        not 403 such HMs. The LoxiLB probe timeout is clamped < interval at
        build time instead (see test_build_endpoint_config_clamps_timeout).
        """
        hm = MockHealthMonitor(delay=5, timeout=5)
        # Must not raise.
        self.driver._validate_healthmonitor(hm)

    def test_build_endpoint_config_clamps_timeout(self):
        """Bug #26: probe duration is clamped strictly below the interval.

        #42: migrated to the LoxiLB EndPoint wire schema — the probe interval is
        ``probeDuration`` (seconds, not ms). delay=5s -> probeDuration clamped to
        (5-1)=4s so it stays strictly below the 5s interval.
        """
        hm = MockHealthMonitor(delay=5, timeout=5)
        member = {"address": "10.0.0.5", "protocol_port": 80}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg["probeDuration"], 4)

    def test_validate_healthmonitor_invalid_retries(self):
        """_validate_healthmonitor flags max_retries out of range."""
        invalid_hm = MockHealthMonitor(max_retries=15)
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver._validate_healthmonitor(invalid_hm)

    def test_validate_healthmonitor_invalid_http_method(self):
        """_validate_healthmonitor flags an unsupported HTTP method."""
        invalid_hm = MockHealthMonitor(type='HTTP', http_method='INVALID_METHOD')
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.driver._validate_healthmonitor(invalid_hm)

    # ---------------------------------------------------------- build helpers

    def test_build_healthmonitor_metadata(self):
        """_build_healthmonitor_metadata returns expected core fields."""
        metadata = self.driver._build_healthmonitor_metadata(self.sample_healthmonitor)
        self.assertEqual(metadata['id'], self.hm_id)
        self.assertEqual(metadata['type'], 'HTTP')
        self.assertEqual(metadata['delay'], 5)
        self.assertEqual(metadata['timeout'], 3)
        self.assertEqual(metadata['max_retries'], 3)
        self.assertEqual(metadata['admin_state_up'], True)

    def test_build_endpoint_config_http(self):
        """_build_endpoint_config builds an HTTP probe (LoxiLB EndPoint schema, #42)."""
        member = {'address': '10.0.0.10', 'protocol_port': 8080}
        config = self.driver._build_endpoint_config(
            self.sample_healthmonitor, member, service_proto="tcp"
        )
        self.assertEqual(config['hostName'], '10.0.0.10')
        self.assertEqual(config['probePort'], 8080)
        self.assertEqual(config['probeType'], 'http')

    def test_build_endpoint_config_tcp(self):
        """_build_endpoint_config builds a TCP probe (LoxiLB EndPoint schema, #42)."""
        tcp_hm = MockHealthMonitor(type='TCP')
        member = {'address': '10.0.0.10', 'protocol_port': 8080}
        config = self.driver._build_endpoint_config(tcp_hm, member, service_proto="tcp")
        self.assertEqual(config['probeType'], 'tcp')
        self.assertNotIn('probeReq', config)

    # ----------------------------------- UPTAKE-02 (D-05): inactiveReTries source

    def test_build_endpoint_config_inactive_retries_from_max_retries_down(self):
        """UPTAKE-02 / D-05: inactiveReTries derives from max_retries_down (the
        down-count == LoxiLB inActTryThr), NOT from max_retries (the up-count)."""
        hm = MockHealthMonitor(type='TCP', max_retries=5, max_retries_down=3)
        member = {'address': '10.0.0.10', 'protocol_port': 80}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg['inactiveReTries'], 3)

    def test_build_endpoint_config_inactive_retries_not_max_retries(self):
        """Regression-lock: a different max_retries must not leak into the probe."""
        hm = MockHealthMonitor(type='TCP', max_retries=9, max_retries_down=2)
        member = {'address': '10.0.0.10', 'protocol_port': 80}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg['inactiveReTries'], 2)
        self.assertNotEqual(cfg['inactiveReTries'], 9)

    def test_build_endpoint_config_inactive_retries_server_fall_threshold(self):
        """Edge: server data_model uses fall_threshold for max_retries_down; the
        existing _get_max_retries_down helper falls back to it (default 0)."""

        class _ServerHM:
            type = 'TCP'
            delay = 5
            timeout = 3
            rise_threshold = 4   # server-side name for max_retries (up-count)
            fall_threshold = 2   # server-side name for max_retries_down
            http_method = 'GET'
            url_path = '/'
            expected_codes = '200'

        member = {'address': '10.0.0.10', 'protocol_port': 80}
        cfg = self.driver._build_endpoint_config(
            _ServerHM(), member, service_proto="tcp"
        )
        self.assertEqual(cfg['inactiveReTries'], 2)

    # ------------------------------------------------------- _get_pool_members

    def test_get_pool_members_empty_when_none_passed(self):
        """#42: _get_pool_members returns [] when no live members are supplied."""
        members = self.driver._get_pool_members('nonexistent-pool')
        self.assertEqual(members, [])

    def test_get_pool_members_empty_when_passed_none(self):
        """#42: explicit members=None resolves to [] (no crash)."""
        members = self.driver._get_pool_members('pool-abcdef', members=None)
        self.assertEqual(members, [])

    # ----------------------------------------------------- operating status

    def test_determine_operating_status_default_online(self):
        """_determine_operating_status defaults to ONLINE."""
        status = self.driver._determine_operating_status({})
        self.assertEqual(status, 'ONLINE')

    # ----------------------------------------------------- endpoint probes

    def test_delete_endpoint_probes(self):
        """_delete_endpoint_probes deletes a probe per created endpoint."""
        metadata = {'endpoints_created': ['10.0.0.10', '10.0.0.11']}
        self.driver._delete_endpoint_probes(self.hm_id, metadata)
        self.assertEqual(self.api_client.delete_endpoint.call_count, 2)

    def test_apply_updates_dict(self):
        """_apply_updates merges update_dict into a dict healthmonitor."""
        hm = {'id': self.hm_id, 'delay': 5}
        updated = self.driver._apply_updates(hm, {'delay': 9})
        self.assertEqual(updated['delay'], 9)

    def test_endpoint_probe_type_map_present(self):
        """The HTTP probe type maps to a supported LoxiLB probe type."""
        self.assertIn('HTTP', constants.ENDPOINT_PROBE_TYPE_MAP)

    # ------------------------------------------------------- #35 UDP_CONNECT

    def test_udp_connect_underscore_resolves_in_maps(self):
        """#35: the driver-internal underscore UDP_CONNECT canonical resolves.

        #28's intent adapter normalizes octavia-lib's hyphenated 'UDP-CONNECT'
        to the underscore form, which the update/merge path then carries into
        the LoxiLB type maps. Both spellings must map to the LoxiLB 'udp' probe.
        """
        for hm_type in ('UDP-CONNECT', 'UDP_CONNECT'):
            self.assertIn(hm_type, constants.ENDPOINT_PROBE_TYPE_MAP)
            self.assertEqual(constants.ENDPOINT_PROBE_TYPE_MAP[hm_type], 'udp')
            self.assertIn(hm_type, constants.HEALTH_MONITOR_TYPE_MAP)
            self.assertEqual(constants.HEALTH_MONITOR_TYPE_MAP[hm_type], 'udp')

    def test_validate_healthmonitor_accepts_udp_connect_underscore(self):
        """#35: _validate_healthmonitor accepts the underscore UDP_CONNECT.

        Regression: the update path 500'd with
        'Unsupported health monitor type: UDP_CONNECT' because the maps were
        keyed only by the hyphenated octavia-lib constant.
        """
        udp_hm = MockHealthMonitor(type='UDP_CONNECT')
        # Must not raise UnsupportedOptionError.
        self.driver._validate_healthmonitor(udp_hm)

    def test_build_endpoint_config_udp_connect_underscore_not_tcp(self):
        """#35: a UDP_CONNECT monitor builds a 'udp' probe, not a TCP fallback.

        _build_endpoint_config uses ENDPOINT_PROBE_TYPE_MAP.get(hm_type, 'tcp'),
        so a missing underscore alias silently degraded a UDP monitor to TCP.
        """
        udp_hm = MockHealthMonitor(type='UDP_CONNECT')
        member = {'address': '10.0.0.10', 'protocol_port': 8080}
        config = self.driver._build_endpoint_config(udp_hm, member, service_proto="udp")
        self.assertEqual(config['probeType'], 'udp')


    # ============================================================= #42
    # Full HM health-feedback feature: program per-member LoxiLB /config/endpoint
    # probes honoring monitor_port, using the LoxiLB EndPoint wire schema
    # (hostName/name/probeType/probePort) so the rule-sync lookup
    # makeEPKey(ip, serviceProtoType, targetPort) matches while the probe runs
    # on monitor_port. _get_pool_members must return the worker-supplied live
    # members rather than always [].

    def _members(self):
        return [
            {"address": "10.2.1.91", "protocol_port": 81},
            {"address": "10.2.2.242", "protocol_port": 81, "monitor_port": 9999},
        ]

    def test_get_pool_members_returns_passed_members(self):
        """#42: _get_pool_members returns the live members passed in (not [])."""
        members = self._members()
        got = self.driver._get_pool_members("pool-abcdef", members=members)
        self.assertEqual(len(got), 2)
        self.assertEqual(got[1]["address"], "10.2.2.242")

    def test_build_endpoint_config_uses_loxilb_endpoint_schema(self):
        """#42: endpoint config uses the LoxiLB EndPoint wire schema (hostName/probeType)."""
        hm = MockHealthMonitor(type="TCP")
        member = {"address": "10.2.1.91", "protocol_port": 81}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg["hostName"], "10.2.1.91")
        self.assertEqual(cfg["probeType"], "tcp")
        # probePort defaults to the member data port when no monitor_port.
        self.assertEqual(cfg["probePort"], 81)

    def test_build_endpoint_config_honors_monitor_port(self):
        """#42: member.monitor_port (9999) becomes the endpoint probePort."""
        hm = MockHealthMonitor(type="TCP")
        member = {"address": "10.2.2.242", "protocol_port": 81, "monitor_port": 9999}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg["probePort"], 9999)

    def test_build_endpoint_config_name_is_rule_lookup_key(self):
        """#42: name == makeEPKey(ip, serviceProtoType, targetPort) so rule-sync matches.

        loxilb syncEPHostState2Rule reads IsEPHostActive(makeEPKey(ip, sType,
        targetPort)); registering the ep-host under that exact key (while probing
        a different monitor_port) is the ONLY way the rule sees the per-member
        probe result. Key = "<ip>_<protoType>_<targetPort>".
        """
        hm = MockHealthMonitor(type="TCP")
        member = {"address": "10.2.2.242", "protocol_port": 81, "monitor_port": 9999}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg["name"], "10.2.2.242_tcp_81")

    def test_build_endpoint_config_http_probereq(self):
        """#42: HTTP HM emits probeReq + probeResp in EndPoint schema."""
        hm = MockHealthMonitor(type="HTTP", http_method="GET", url_path="/healthz",
                               expected_codes="200")
        member = {"address": "10.2.1.91", "protocol_port": 81}
        cfg = self.driver._build_endpoint_config(hm, member, service_proto="tcp")
        self.assertEqual(cfg["probeType"], "http")
        self.assertIn("/healthz", cfg["probeReq"])
        self.assertEqual(cfg["probeResp"], "200")

    def test_create_programs_per_member_endpoints(self):
        """#42: create() with live members POSTs one /config/endpoint per member."""
        self.api_client.reset_mock()
        hm = MockHealthMonitor(type="TCP")
        self.driver.create(hm, members=self._members(), service_proto="tcp")
        self.assertEqual(self.api_client.create_endpoint.call_count, 2)
        posted = [c.args[0] for c in self.api_client.create_endpoint.call_args_list]
        ports = sorted(p["probePort"] for p in posted)
        self.assertEqual(ports, [81, 9999])

    def test_delete_removes_per_member_endpoints(self):
        """#42: delete() with live members removes each member's probe."""
        hm = MockHealthMonitor(type="TCP")
        self.driver.create(hm, members=self._members(), service_proto="tcp")
        self.api_client.reset_mock()
        self.driver.delete(hm, members=self._members(), service_proto="tcp")
        self.assertEqual(self.api_client.delete_endpoint.call_count, 2)

    def test_create_without_members_is_safe_noop_on_probes(self):
        """#42: create() with no members programs zero probes (no crash)."""
        self.api_client.reset_mock()
        hm = MockHealthMonitor(type="TCP")
        result = self.driver.create(hm, members=[], service_proto="tcp")
        self.assertEqual(self.api_client.create_endpoint.call_count, 0)
        self.assertEqual(result["provisioning_status"], "ACTIVE")


if __name__ == "__main__":
    unittest.main()
