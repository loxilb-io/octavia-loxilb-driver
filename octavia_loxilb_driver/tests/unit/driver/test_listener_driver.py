"""Unit tests for Listener driver (ARCH-02/EXT-01: real-SQLite ResourceMappingStore).

Crash sites M3 and B3 closed in Plan 04-08: the ListenerDriver no longer calls
``resource_mapper.loadbalancer_to_loxilb`` / ``store_mapping`` and no longer
touches the legacy in-memory mapping cache. These tests pass a real
in-memory SQLite ``ResourceMappingStore`` as the ``resource_mapper`` and assert
mapping state directly via ``store.get_by_octavia_id``.

M4 behavioral change exercised here: ``get()`` has no LoxiLB-API recovery
fallback. A missing store mapping raises ``LoxiLBResourceNotFoundException``.
"""

import unittest
from unittest.mock import MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.common.exceptions import (
    LoxiLBResourceNotFoundException,
)
from octavia_loxilb_driver.db.models import Base, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver.listener_driver import ListenerDriver


class TestListenerDriver(unittest.TestCase):
    """Test Listener driver functionality against a real SQLite store."""

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.store = ResourceMappingStore(session_factory=self.Session)

        self.api_client = MagicMock()
        self.config = MagicMock()
        self.driver = ListenerDriver(self.api_client, self.store, self.config)

        self.listener = {
            "id": "listener-1",
            "protocol": "TCP",
            "protocol_port": 80,
            "admin_state_up": True,
            "name": "l1",
        }
        self.loadbalancer = {
            "id": "lb-1",
            "project_id": "proj-1",
            "vip": {"ip_address": "192.168.1.100"},
        }
        # service_key matches utils.get_loxilb_service_key(vip, port, 'tcp')
        self.service_key = "192.168.1.100:80/tcp"

    def tearDown(self):
        self.engine.dispose()

    def _insert(self, listener_id, service_name):
        session = self.Session()
        try:
            session.add(
                LoxiLBResourceMapping(
                    octavia_id=listener_id,
                    project_id="proj-1",
                    octavia_resource_type="listener",
                    service_name=service_name,
                    vip="192.168.1.100",
                    port=80,
                    original_protocol="TCP",
                )
            )
            session.commit()
        finally:
            session.close()

    def test_create_stores_mapping(self):
        """create() persists a listener mapping row in the store."""
        self.api_client.create_loadbalancer.return_value = {}

        self.driver.create(self.listener, self.loadbalancer)

        self.assertIsNotNone(self.store.get_by_octavia_id("listener-1"))

    def test_create_pool_less_listener_defers_loxilb_post(self):
        """Regression (endpoints-range): a listener created before its pool/members
        translates to a rule with zero endpoints. LoxiLB rejects a zero-endpoint
        rule POST ("endpoints-range error", loxinet/rules.go:2108), so create()
        must DEFER the create_loadbalancer POST — the rule is formed on the first
        member-add — while still recording the mapping and reporting ACTIVE.

        Before the fix this POSTed the empty rule, LoxiLB 400'd it, and the LB was
        reset to ERROR under the standard Octavia order (listener -> pool -> member).
        """
        result = self.driver.create(self.listener, self.loadbalancer)

        # No rule POSTed for an endpoint-less listener ...
        self.api_client.create_loadbalancer.assert_not_called()
        # ... but the listener is still tracked and reported ACTIVE.
        self.assertIsNotNone(self.store.get_by_octavia_id("listener-1"))
        self.assertEqual(result["status"]["provisioning_status"], "ACTIVE")

    def test_create_with_orm_flavor_object_does_not_crash(self):
        """Regression: loadbalancer.flavor as a non-dict (octavia Flavor ORM
        object) must NOT raise "argument of type 'Flavor' is not iterable".

        In the controller-worker path loadbalancer.flavor is a Flavor ORM
        object, not a flavor-metadata dict. The prior `"vip_mode" in _flavor`
        membership test crashed every A/S-flavored listener create; the fix
        guards on isinstance(dict) and falls back to config.vip_mode otherwise.
        """
        self.api_client.create_loadbalancer.return_value = {}
        self.config.vip_mode = "l2_aap"
        self.config.nat_mode = None

        class _Flavor:  # mimics an octavia Flavor ORM object: not iterable
            flavor_id = "fl-1"

        lb = dict(self.loadbalancer)
        lb["flavor"] = _Flavor()

        # Must not raise (pre-fix: TypeError 'Flavor'/'_Flavor' not iterable).
        self.driver.create(self.listener, lb)
        self.assertIsNotNone(self.store.get_by_octavia_id("listener-1"))

    def test_create_idempotency(self):
        """create() on an existing mapping delegates to the update path."""
        self._insert("listener-1", self.service_key)

        from unittest import mock

        with mock.patch.object(self.driver, "update") as mock_update:
            mock_update.return_value = {"status": {"id": "listener-1"}}
            self.driver.create(self.listener, self.loadbalancer)
            mock_update.assert_called_once()

        # No duplicate row — still exactly one mapping for listener-1.
        session = self.Session()
        try:
            rows = (
                session.query(LoxiLBResourceMapping)
                .filter_by(octavia_id="listener-1")
                .all()
            )
            self.assertEqual(len(rows), 1)
        finally:
            session.close()

    def test_delete_removes_mapping(self):
        """delete() removes the listener mapping row."""
        self._insert("listener-1", self.service_key)
        self.api_client.delete_loadbalancer_rule.return_value = None

        self.driver.delete({"id": "listener-1"})

        self.assertIsNone(self.store.get_by_octavia_id("listener-1"))

    def test_delete_idempotent_when_missing(self):
        """delete() returns without raising when no mapping exists."""
        result = self.driver.delete({"id": "listener-1"})

        self.assertEqual(result["status"]["provisioning_status"], "DELETED")

    def test_get_returns_data_when_mapped(self):
        """get() returns an Octavia listener dict when a mapping + service exist."""
        self._insert("listener-1", self.service_key)
        self.api_client.list_loadbalancers.return_value = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                    "name": "l1",
                }
            }
        ]

        result = self.driver.get("listener-1")

        self.assertEqual(result["id"], "listener-1")
        self.assertEqual(result["protocol_port"], 80)

    def test_get_raises_when_not_mapped(self):
        """M4: no store mapping -> LoxiLBResourceNotFoundException (no API fallback)."""
        self.api_client.list_loadbalancers.return_value = []

        with self.assertRaises(LoxiLBResourceNotFoundException):
            self.driver.get("listener-1")

    def _listener_with_member(self):
        """A listener carrying a default_pool with one member so the translated
        rule has a non-empty endpoint list and create() actually POSTs (not
        defers)."""
        return {
            "id": "listener-1",
            "protocol": "TCP",
            "protocol_port": 80,
            "admin_state_up": True,
            "name": "l1",
            "default_pool": {
                "id": "pool-1",
                "protocol": "TCP",
                "lb_algorithm": "ROUND_ROBIN",
                "members": [
                    {
                        "id": "m-1",
                        "address": "10.0.4.5",
                        "protocol_port": 80,
                        "weight": 1,
                        "admin_state_up": True,
                    }
                ],
            },
        }

    def test_create_bgp_flavor_sets_service_bgp(self):
        """VIP-01/D-01/D-04: a {"vip_mode":"bgp"} flavor on the listener POST path
        yields serviceArguments.bgp True and honours nat_mode (mode != 1).

        Exercises the REAL translator (Edit 1) — only api_client is mocked.
        """
        self.api_client.create_loadbalancer.return_value = {}
        self.config.vip_mode = "l2_aap"  # global default; flavor must override
        self.config.nat_mode = "SNAT"  # -> fullnat (2), honoured under bgp

        lb = dict(self.loadbalancer)
        lb["flavor"] = {"vip_mode": "bgp"}

        self.driver.create(self._listener_with_member(), lb)

        self.api_client.create_loadbalancer.assert_called_once()
        svc = self.api_client.create_loadbalancer.call_args[0][0]["serviceArguments"]
        self.assertIs(svc["bgp"], True)
        self.assertNotEqual(svc.get("mode"), 1)

    def test_create_no_flavor_keeps_bgp_off_and_onearm(self):
        """Regression: no flavor -> global l2_aap default -> bgp False, mode == 1."""
        self.api_client.create_loadbalancer.return_value = {}
        self.config.vip_mode = "l2_aap"
        self.config.nat_mode = "SNAT"

        lb = dict(self.loadbalancer)
        lb["flavor"] = {}

        self.driver.create(self._listener_with_member(), lb)

        self.api_client.create_loadbalancer.assert_called_once()
        svc = self.api_client.create_loadbalancer.call_args[0][0]["serviceArguments"]
        self.assertIs(svc["bgp"], False)
        self.assertEqual(svc["mode"], 1)

    def test_create_as_topology_flavor_does_not_set_bgp(self):
        """Regression: an A/S loadbalancer_topology flavor dict (no vip_mode key)
        must not crash and must not set bgp."""
        self.api_client.create_loadbalancer.return_value = {}
        self.config.vip_mode = "l2_aap"
        self.config.nat_mode = "SNAT"

        lb = dict(self.loadbalancer)
        lb["flavor"] = {"loadbalancer_topology": "ACTIVE_STANDBY"}

        self.driver.create(self._listener_with_member(), lb)

        self.api_client.create_loadbalancer.assert_called_once()
        svc = self.api_client.create_loadbalancer.call_args[0][0]["serviceArguments"]
        self.assertIs(svc["bgp"], False)

    def test_update_calls_get_by_octavia_id(self):
        """update() looks up the existing mapping via get_by_octavia_id."""
        self._insert("listener-1", self.service_key)
        # Recreation path: delete then create the LoxiLB service. Provide a
        # complete listener so the inner create() validation passes.
        self.api_client.delete_loadbalancer_rule.return_value = None
        self.api_client.create_loadbalancer.return_value = {}

        from unittest import mock

        old_listener = {**self.listener}

        with mock.patch.object(
            self.store, "get_by_octavia_id", wraps=self.store.get_by_octavia_id
        ) as spy:
            self.driver.update(old_listener, {}, self.loadbalancer)
            spy.assert_any_call("listener-1")


if __name__ == "__main__":
    unittest.main()
