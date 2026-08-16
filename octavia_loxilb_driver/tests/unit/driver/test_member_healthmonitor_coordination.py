"""Member ↔ Health Monitor coordination tests (Plan 04-09: M2 + B3 closure).

Rewritten to use a SINGLE shared in-memory SQLite ``ResourceMappingStore``
passed to BOTH the MemberDriver and the HealthMonitorDriver, replacing the
legacy fake in-memory mapping dicts. Coordination state (member, pool,
healthmonitor rows) is pre-populated via ``store.insert_resource_mapping``.
"""

import unittest
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.db.models import Base, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver.healthmonitor_driver import HealthMonitorDriver
from octavia_loxilb_driver.driver.member_driver import MemberDriver


class TestMemberHealthMonitorCoordination(unittest.TestCase):
    """Coordination between member and health monitor drivers via a shared store."""

    def setUp(self):
        """Set up a single shared SQLite store for both drivers."""
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        # M2: one shared store backs BOTH drivers.
        self.store = ResourceMappingStore(session_factory=self.Session)

        self.config = MagicMock()
        self.api_client = MagicMock()
        self.resource_mapper = self.store

        self.member_driver = MemberDriver(
            self.api_client, self.resource_mapper, self.config
        )
        self.hm_driver = HealthMonitorDriver(
            self.api_client, self.resource_mapper, self.config
        )

    def tearDown(self):
        self.engine.dispose()

    def _seed(self, octavia_id, service_name, resource_type):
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

    def test_shared_store_visible_to_both_drivers(self):
        """A row inserted via one driver's mapper is visible to the other."""
        self._seed("pool-123", "pool-pool-123", "pool")

        # Both drivers share the same store instance.
        self.assertIs(self.member_driver.resource_mapper, self.hm_driver.resource_mapper)
        self.assertEqual(
            self.member_driver.resource_mapper.get_by_octavia_id("pool-123"),
            "pool-pool-123",
        )
        self.assertEqual(
            self.hm_driver.resource_mapper.get_by_octavia_id("pool-123"),
            "pool-pool-123",
        )

    def test_member_cleanup_health_monitor_endpoints(self):
        """member._cleanup_health_monitor_endpoints instantiates a HM driver."""
        mock_hm_driver = MagicMock()
        mock_hm_driver.remove_member_endpoint_probe.return_value = True

        with patch(
            "octavia_loxilb_driver.driver.healthmonitor_driver.HealthMonitorDriver"
        ) as mock_hm_cls:
            mock_hm_cls.return_value = mock_hm_driver
            self.member_driver._cleanup_health_monitor_endpoints(
                "pool-123", "10.0.0.10", 8080
            )

        mock_hm_cls.assert_called_once_with(
            self.api_client, self.resource_mapper, self.config
        )
        mock_hm_driver.remove_member_endpoint_probe.assert_called_once_with(
            "pool-123", "10.0.0.10", 8080
        )

    def test_member_cleanup_health_monitor_endpoints_failure(self):
        """Cleanup failures are swallowed (must not raise)."""
        mock_hm_driver = MagicMock()
        mock_hm_driver.remove_member_endpoint_probe.side_effect = Exception("boom")

        with patch(
            "octavia_loxilb_driver.driver.healthmonitor_driver.HealthMonitorDriver"
        ) as mock_hm_cls:
            mock_hm_cls.return_value = mock_hm_driver
            try:
                self.member_driver._cleanup_health_monitor_endpoints(
                    "pool-123", "10.0.0.10", 8080
                )
            except Exception as e:  # pragma: no cover
                self.fail(f"cleanup must not raise: {e}")

    def test_member_delete_with_health_monitor_coordination(self):
        """Member deletion coordinates HM cleanup and removes the mapping row."""
        # Seed the member mapping so delete() proceeds past the existence check.
        self._seed("member-123", "member-member-123", "member")

        member = {
            "id": "member-123",
            "address": "10.0.0.10",
            "protocol_port": 8080,
            "pool_id": "pool-123",
        }

        mock_hm_driver = MagicMock()
        mock_hm_driver.remove_member_endpoint_probe.return_value = True

        with patch(
            "octavia_loxilb_driver.driver.healthmonitor_driver.HealthMonitorDriver"
        ) as mock_hm_cls:
            mock_hm_cls.return_value = mock_hm_driver
            result = self.member_driver.delete(member)

        mock_hm_driver.remove_member_endpoint_probe.assert_called_once_with(
            "pool-123", "10.0.0.10", 8080
        )
        self.assertEqual(result, "member-123")
        # Mapping row removed via the shared store.
        self.assertIsNone(self.store.get_by_octavia_id("member-123"))

    def test_member_create_visible_to_hm_driver(self):
        """A member created via MemberDriver is resolvable through the HM driver's mapper."""
        member = {
            "id": "member-999",
            "address": "10.0.0.20",
            "protocol_port": 8080,
            "weight": 1,
            "admin_state_up": True,
            "pool_id": "pool-123",
        }
        self.member_driver.create(member)

        self.assertEqual(
            self.hm_driver.resource_mapper.get_by_octavia_id("member-999"),
            "member-member-999",
        )

    def test_hm_create_visible_to_member_driver(self):
        """An HM created via HealthMonitorDriver is resolvable through the member driver's mapper."""

        class _HM:
            id = "hm-777"
            type = "TCP"
            delay = 5
            timeout = 3
            max_retries = 3
            pool_id = "pool-123"
            project_id = "proj-1"
            http_method = "GET"
            url_path = "/"
            expected_codes = "200"

        self.hm_driver.create(_HM())

        self.assertIsNotNone(
            self.member_driver.resource_mapper.get_by_octavia_id("hm-777")
        )

    def test_coordination_member_pool_hm_rows_coexist(self):
        """Member, pool, and HM rows coexist in the shared store without collision."""
        self._seed("member-123", "member-member-123", "member")
        self._seed("pool-123", "pool-pool-123", "pool")
        self._seed("hm-456", "loxilb_proj-1_pool-123_healthmonitor", "healthmonitor")

        self.assertEqual(self.store.get_by_octavia_id("member-123"), "member-member-123")
        self.assertEqual(self.store.get_by_octavia_id("pool-123"), "pool-pool-123")
        self.assertEqual(
            self.store.get_by_octavia_id("hm-456"),
            "loxilb_proj-1_pool-123_healthmonitor",
        )


    # ============================================================= #42
    # Member CRUD while an HM exists must (de)program that member's per-member
    # /config/endpoint probe, not just recompute the rule.

    def _ctx_pool_with_hm(self, members):
        hm = {"type": "TCP", "delay": 5, "timeout": 3, "max_retries": 3}
        return {
            "id": "pool-123",
            "protocol": "TCP",
            "lb_algorithm": "ROUND_ROBIN",
            "healthmonitor": hm,
            "members": members,
        }

    def _ctx_lb_listener(self):
        lb = {"id": "lb-1", "vip_address": "10.1.1.10", "flavor": {"vip_mode": "l2_aap"}}
        listener = {"protocol": "TCP", "protocol_port": 81}
        return lb, listener

    def test_member_add_with_hm_programs_member_probe(self):
        """#42: adding a member to a pool that has an HM programs that member's probe."""
        self._seed("member-new", "member-member-new", "member")
        member = {
            "id": "member-new",
            "address": "10.2.2.242",
            "protocol_port": 81,
            "monitor_port": 9999,
            "weight": 1,
            "pool_id": "pool-123",
        }
        pool = self._ctx_pool_with_hm([member])
        lb, listener = self._ctx_lb_listener()
        self.api_client.reset_mock()
        self.member_driver._update_pool_service_for_member_change(
            member, pool=pool, listener=listener, loadbalancer=lb
        )
        # An ep-probe is POSTed for the new member, honoring monitor_port=9999.
        self.assertTrue(self.api_client.create_endpoint.called)
        posted = self.api_client.create_endpoint.call_args[0][0]
        self.assertEqual(posted["probePort"], 9999)
        self.assertEqual(posted["name"], "10.2.2.242_tcp_81")

    def test_member_add_without_hm_programs_no_probe(self):
        """#42: adding a member to a pool with NO HM does not POST any ep-probe."""
        self._seed("member-new", "member-member-new", "member")
        member = {
            "id": "member-new",
            "address": "10.2.1.91",
            "protocol_port": 81,
            "pool_id": "pool-123",
        }
        pool = {
            "id": "pool-123",
            "protocol": "TCP",
            "lb_algorithm": "ROUND_ROBIN",
            "members": [member],
        }
        lb, listener = self._ctx_lb_listener()
        self.api_client.reset_mock()
        self.member_driver._update_pool_service_for_member_change(
            member, pool=pool, listener=listener, loadbalancer=lb
        )
        self.assertFalse(self.api_client.create_endpoint.called)

    # ============================================================= VIP-01/D-01/D-04
    # The AUTHORITATIVE datapath POST (member_driver.py:560) must carry
    # serviceArguments.bgp derived from the per-LB flavor vip_mode. This is the
    # literal reported-broken path.

    def test_member_add_with_bgp_flavor_sets_service_bgp(self):
        """VIP-01/D-01/D-04: member-add POST with a {"vip_mode":"bgp"} flavor dict
        yields serviceArguments.bgp True and honours nat_mode (mode != 1).

        Uses the REAL translator (Edit 1) — only api_client is mocked.
        """
        self.config.vip_mode = "l2_aap"  # global default; flavor must override
        self.config.nat_mode = "SNAT"  # -> fullnat (2), honoured under bgp
        self._seed("member-bgp", "member-member-bgp", "member")
        member = {
            "id": "member-bgp",
            "address": "10.2.2.243",
            "protocol_port": 81,
            "weight": 1,
            "pool_id": "pool-123",
        }
        pool = {
            "id": "pool-123",
            "protocol": "TCP",
            "lb_algorithm": "ROUND_ROBIN",
            "members": [member],
        }
        lb = {
            "id": "lb-1",
            "vip_address": "10.1.1.10",
            "flavor": {"vip_mode": "bgp"},
        }
        listener = {"protocol": "TCP", "protocol_port": 81}
        self.api_client.reset_mock()
        self.member_driver._update_pool_service_for_member_change(
            member, pool=pool, listener=listener, loadbalancer=lb
        )
        self.assertTrue(self.api_client.create_loadbalancer.called)
        svc = self.api_client.create_loadbalancer.call_args[0][0]["serviceArguments"]
        self.assertIs(svc["bgp"], True)
        self.assertNotEqual(svc.get("mode"), 1)

    def test_member_add_no_flavor_keeps_default_bgp_off(self):
        """Regression: no-flavor member-add preserves the global l2_aap onearm
        default via the member path — bgp False, mode == 1."""
        self.config.vip_mode = "l2_aap"
        self.config.nat_mode = "SNAT"
        self._seed("member-plain", "member-member-plain", "member")
        member = {
            "id": "member-plain",
            "address": "10.2.2.244",
            "protocol_port": 81,
            "weight": 1,
            "pool_id": "pool-123",
        }
        pool = {
            "id": "pool-123",
            "protocol": "TCP",
            "lb_algorithm": "ROUND_ROBIN",
            "members": [member],
        }
        lb = {"id": "lb-1", "vip_address": "10.1.1.10", "flavor": {}}
        listener = {"protocol": "TCP", "protocol_port": 81}
        self.api_client.reset_mock()
        self.member_driver._update_pool_service_for_member_change(
            member, pool=pool, listener=listener, loadbalancer=lb
        )
        self.assertTrue(self.api_client.create_loadbalancer.called)
        svc = self.api_client.create_loadbalancer.call_args[0][0]["serviceArguments"]
        self.assertIs(svc["bgp"], False)
        self.assertEqual(svc["mode"], 1)

    def test_member_remove_with_hm_removes_member_probe(self):
        """#42: removing a member from a pool with an HM tears down that member's probe."""
        self._seed("member-old", "member-member-old", "member")
        member = {
            "id": "member-old",
            "address": "10.2.2.242",
            "protocol_port": 81,
            "monitor_port": 9999,
            "pool_id": "pool-123",
        }
        pool = self._ctx_pool_with_hm([])  # member already gone from snapshot
        lb, listener = self._ctx_lb_listener()
        self.api_client.reset_mock()
        self.member_driver._update_pool_service_for_member_change(
            member, removing_member=True, pool=pool, listener=listener, loadbalancer=lb
        )
        self.assertTrue(self.api_client.delete_endpoint.called)


if __name__ == "__main__":
    unittest.main()
