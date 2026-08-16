"""Unit tests for ID mapping in load balancer driver (Plan 04-07).

Rewritten for crash sites M3 + B3: the driver no longer uses the legacy
in-memory mapping dict or the deleted resource_mapper translator methods.
The resource_mapper is now a real ResourceMappingStore backed by an in-memory
SQLite database (no mocking of store methods — store state is asserted directly).

Note: the standalone ``utils.create_id_mapping_cache`` helper and its
``test_*`` coverage are retained because that utility is still used elsewhere
in the codebase (JSON-cache migration path); these tests do NOT exercise the
driver and do NOT touch ``resource_mapper`` state.
"""

import json
import logging
import unittest
from unittest import mock
from unittest.mock import MagicMock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.common import exceptions, utils
from octavia_loxilb_driver.db.models import Base
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver import loadbalancer_driver


class TestLoadBalancerDriverIDMapping(unittest.TestCase):
    """Test ID mapping functionality in LoadBalancerDriver against a real store."""

    def setUp(self):
        """Set up test fixtures with an in-memory SQLite ResourceMappingStore."""
        self.config = mock.MagicMock()
        self.api_client = mock.MagicMock()

        # Real SQLite store (TestGetByOctaviaIdDetachedRegression pattern).
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.store = ResourceMappingStore(session_factory=self.Session)
        self.resource_mapper = self.store

        self.driver = loadbalancer_driver.LoadBalancerDriver(
            self.api_client, self.resource_mapper, self.config
        )

        # Sample test data
        self.sample_loadbalancer = {
            "loadbalancer_id": "lb-12345",
            "id": "lb-12345",
            "project_id": "proj-1",
            "vip_address": "192.168.1.100",
            "listeners": [
                {
                    "id": "listener-12345",
                    "protocol": "HTTP",
                    "protocol_port": 80,
                    "default_pool": {
                        "id": "pool-12345",
                        "protocol": "HTTP",
                        "lb_algorithm": "ROUND_ROBIN",
                        "members": [
                            {
                                "id": "member-1",
                                "address": "10.0.0.10",
                                "protocol_port": 8080,
                                "weight": 1,
                                "admin_state_up": True,
                            }
                        ],
                    },
                }
            ],
        }

        self.loxilb_service_key = "192.168.1.100:80/tcp"
        # CR-03: per-listener mappings are keyed on a composite
        # "{lb_id}:{listener_id}" PK so multi-listener LBs don't collide.
        self.lb_listener_key = "lb-12345:listener-12345"

    def tearDown(self):
        """Dispose of the SQLite engine."""
        self.engine.dispose()

    def test_create_stores_id_mapping(self):
        """Test that create operation persists a mapping row in the store."""
        self.api_client.get_loadbalancer.side_effect = (
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-12345"
            )
        )
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        # Execute create
        self.driver.create(self.sample_loadbalancer)

        # Verify ID mapping was stored in the real store under the per-listener
        # composite key (CR-03), not the bare lb_id.
        stored_key = self.store.get_by_octavia_id(self.lb_listener_key)
        self.assertEqual(stored_key, self.loxilb_service_key)

    def test_delete_removes_id_mapping(self):
        """Test that delete operation removes the mapping row from the store."""
        # Pre-store mapping under the per-listener composite key (CR-03).
        self.store.insert_resource_mapping(
            octavia_id=self.lb_listener_key,
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name=self.loxilb_service_key,
            vip="192.168.1.100",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )

        self.api_client.delete_loadbalancer.return_value = {"status": "success"}

        # Execute delete
        self.driver.delete(self.sample_loadbalancer)

        # Verify mapping was removed (CR-03: enumerates per-listener keys).
        self.assertIsNone(self.store.get_by_octavia_id(self.lb_listener_key))

    def test_multi_listener_create_persists_all_mappings(self):
        """CR-03: each listener of a multi-listener LB gets its own mapping row.

        Previously every listener was keyed on the bare lb_id, so listeners
        2..N raised a swallowed IntegrityError and only the first service was
        recoverable on delete (the others leaked). With the composite
        ("{lb_id}:{listener_id}") key every listener persists distinctly and
        delete tears down ALL of them.
        """
        multi_lb = {
            "loadbalancer_id": "lb-multi",
            "id": "lb-multi",
            "project_id": "proj-1",
            "vip_address": "192.168.1.200",
            "listeners": [
                {"id": "lsnr-a", "protocol": "HTTP", "protocol_port": 80},
                {"id": "lsnr-b", "protocol": "HTTP", "protocol_port": 8080},
            ],
        }
        self.api_client.get_loadbalancer.side_effect = (
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-multi"
            )
        )
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        self.driver.create(multi_lb)

        key_a = self.store.get_by_octavia_id("lb-multi:lsnr-a")
        key_b = self.store.get_by_octavia_id("lb-multi:lsnr-b")
        self.assertEqual(key_a, "192.168.1.200:80/tcp")
        self.assertEqual(key_b, "192.168.1.200:8080/tcp")
        self.assertNotEqual(key_a, key_b)

        # Delete must tear down BOTH services and remove BOTH mappings.
        self.api_client.delete_loadbalancer.return_value = {"status": "success"}
        self.driver.delete(multi_lb)

        self.assertIsNone(self.store.get_by_octavia_id("lb-multi:lsnr-a"))
        self.assertIsNone(self.store.get_by_octavia_id("lb-multi:lsnr-b"))
        self.assertEqual(self.api_client.delete_loadbalancer.call_count, 2)

    def test_create_rollback_leaves_no_mapping(self):
        """Test that a create failure leaves no mapping row behind."""
        self.api_client.get_loadbalancer.side_effect = (
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-12345"
            )
        )
        self.api_client.create_loadbalancer.side_effect = RuntimeError("boom")

        with self.assertRaises(Exception):
            self.driver.create(self.sample_loadbalancer)

        # No mapping row should remain
        self.assertIsNone(self.store.get_by_octavia_id("lb-12345"))

    def test_get_uses_id_mapping(self):
        """Test that get operation uses the store and returns a dict (no AttributeError)."""
        self.store.insert_resource_mapping(
            octavia_id="lb-12345",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name=self.loxilb_service_key,
            vip="192.168.1.100",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )

        mock_loxilb_service = {
            "serviceArguments": {
                "externalIP": "192.168.1.100",
                "port": 80,
                "protocol": "tcp",
                "name": "test-lb",
            },
            "endpoints": [],
        }
        self.api_client.get_loadbalancer.return_value = mock_loxilb_service

        result = self.driver.get("lb-12345")

        # API called with the correct service key
        self.api_client.get_loadbalancer.assert_called_once_with(
            self.loxilb_service_key, lb_id="lb-12345"
        )
        self.assertEqual(result["id"], "lb-12345")
        self.assertEqual(result["vip_address"], "192.168.1.100")

    def test_get_recovers_missing_mapping(self):
        """Test that get can recover a missing mapping via deterministic-ID scan."""
        mock_loxilb_services = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                    "name": "test-lb",
                },
                "endpoints": [],
            }
        ]
        self.api_client.list_loadbalancers.return_value = mock_loxilb_services
        self.api_client.get_loadbalancer.return_value = mock_loxilb_services[0]

        expected_id = utils.generate_deterministic_id(
            "loadbalancer", external_ip="192.168.1.100", port=80, protocol="tcp"
        )

        result = self.driver.get(expected_id)

        # Mapping recovered into the store
        stored_key = self.store.get_by_octavia_id(expected_id)
        self.assertEqual(stored_key, self.loxilb_service_key)
        self.assertEqual(result["id"], expected_id)

    def test_get_all_maintains_mappings(self):
        """Test that get_all enumerates services and persists discovery rows."""
        mock_loxilb_services = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                    "name": "test-lb-1",
                },
                "endpoints": [],
            },
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.101",
                    "port": 443,
                    "protocol": "tcp",
                    "name": "test-lb-2",
                },
                "endpoints": [],
            },
        ]
        self.api_client.list_loadbalancers.return_value = mock_loxilb_services

        results = self.driver.get_all()

        self.assertEqual(len(results), 2)
        for result in results:
            lb_id = result["id"]
            stored_key = self.store.get_by_octavia_id(lb_id)
            self.assertIsNotNone(stored_key)

    def test_deterministic_id_consistency(self):
        """Test that deterministic IDs are consistent across calls."""
        id1 = utils.generate_deterministic_id(
            "loadbalancer", external_ip="192.168.1.100", port=80, protocol="tcp"
        )
        id2 = utils.generate_deterministic_id(
            "loadbalancer", external_ip="192.168.1.100", port=80, protocol="tcp"
        )
        self.assertEqual(id1, id2)

        id3 = utils.generate_deterministic_id(
            "loadbalancer", external_ip="192.168.1.101", port=80, protocol="tcp"
        )
        self.assertNotEqual(id1, id3)

    def test_id_mapping_cache_operations(self):
        """Test all standalone ID mapping cache utility operations (no driver/store)."""
        cache = utils.create_id_mapping_cache()

        utils.store_id_mapping(
            cache,
            "octavia-id-123",
            "loxilb-key-456",
            "loadbalancer",
            {"test": "metadata"},
        )

        loxilb_key = utils.get_loxilb_key_from_octavia_id(cache, "octavia-id-123")
        self.assertEqual(loxilb_key, "loxilb-key-456")

        octavia_id = utils.get_octavia_id_from_loxilb_key(cache, "loxilb-key-456")
        self.assertEqual(octavia_id, "octavia-id-123")

        metadata = utils.get_id_mapping_metadata(cache, "octavia-id-123")
        self.assertEqual(metadata["resource_type"], "loadbalancer")
        self.assertEqual(metadata["test"], "metadata")

        utils.remove_id_mapping(cache, "octavia-id-123")
        self.assertIsNone(
            utils.get_loxilb_key_from_octavia_id(cache, "octavia-id-123")
        )

    def test_recovery_from_persistent_storage(self):
        """Test recovery of standalone ID mapping cache from persistent storage."""
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(
            mode="w", delete=False, suffix=".json"
        ) as f:
            storage_data = {
                "octavia_to_loxilb": {
                    "lb-12345": "192.168.1.100:80/tcp",
                    "lb-67890": "192.168.1.101:443/tcp",
                },
                "loxilb_to_octavia": {
                    "192.168.1.100:80/tcp": "lb-12345",
                    "192.168.1.101:443/tcp": "lb-67890",
                },
                "resource_metadata": {
                    "lb-12345": {
                        "resource_type": "loadbalancer",
                        "external_ip": "192.168.1.100",
                        "port": 80,
                        "protocol": "tcp",
                    }
                },
                "version": "1.0",
            }
            json.dump(storage_data, f)
            temp_path = f.name

        try:
            cache = utils.create_id_mapping_cache(temp_path)
            self.assertEqual(len(cache["octavia_to_loxilb"]), 2)
            self.assertEqual(
                cache["octavia_to_loxilb"]["lb-12345"], "192.168.1.100:80/tcp"
            )
            self.assertEqual(
                cache["loxilb_to_octavia"]["192.168.1.100:80/tcp"], "lb-12345"
            )
        finally:
            os.unlink(temp_path)

    def test_recovery_from_loxilb_scan(self):
        """Test standalone recovery by scanning LoxiLB services."""
        mock_services = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                    "name": "test-service-1",
                },
                "endpoints": [],
            },
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.101",
                    "port": 443,
                    "protocol": "tcp",
                    "name": "test-service-2",
                },
                "endpoints": [],
            },
        ]

        mock_api_client = mock.MagicMock()
        mock_api_client.list_loadbalancers.return_value = mock_services

        cache = utils.create_id_mapping_cache()

        # resource_mapper arg is unused by recover_id_mappings_from_loxilb.
        recovered_count = utils.recover_id_mappings_from_loxilb(
            cache, mock_api_client, MagicMock()
        )

        self.assertEqual(recovered_count, 2)
        self.assertEqual(len(cache["octavia_to_loxilb"]), 2)

        for service in mock_services:
            service_args = service["serviceArguments"]
            expected_id = utils.generate_deterministic_id(
                "loadbalancer",
                external_ip=service_args["externalIP"],
                port=service_args["port"],
                protocol=service_args["protocol"],
            )
            service_key = utils.get_loxilb_service_key(
                service_args["externalIP"],
                service_args["port"],
                service_args["protocol"],
            )
            self.assertIn(expected_id, cache["octavia_to_loxilb"])
            self.assertEqual(cache["octavia_to_loxilb"][expected_id], service_key)

    def test_driver_startup_recovery(self):
        """Test standalone driver startup recovery behavior."""
        mock_services = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                },
                "endpoints": [],
            }
        ]

        mock_api_client = mock.MagicMock()
        mock_api_client.list_loadbalancers.return_value = mock_services

        cache = utils.create_id_mapping_cache()
        recovered_count = utils.recover_id_mappings_from_loxilb(
            cache, mock_api_client, MagicMock()
        )

        self.assertEqual(recovered_count, 1)
        self.assertEqual(len(cache["octavia_to_loxilb"]), 1)

    def test_mapping_consistency_check(self):
        """Test basic mapping consistency operations against the real store."""
        self.store.insert_resource_mapping(
            octavia_id="lb-12345",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name="192.168.1.100:80/tcp",
            vip="192.168.1.100",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )
        self.store.insert_resource_mapping(
            octavia_id="lb-orphaned",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name="192.168.1.999:80/tcp",
            vip="192.168.1.999",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )

        self.assertEqual(len(self.store.list_all_lb_mappings()), 2)

        key1 = self.store.get_by_octavia_id("lb-12345")
        self.assertEqual(key1, "192.168.1.100:80/tcp")

        key2 = self.store.get_by_octavia_id("lb-orphaned")
        self.assertEqual(key2, "192.168.1.999:80/tcp")

    def test_persistent_storage_operations(self):
        """Test standalone persistent-storage save/load of the legacy cache utility."""
        import os
        import tempfile

        with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as f:
            temp_path = f.name

        try:
            cache = utils.create_id_mapping_cache(temp_path)

            utils.store_id_mapping(
                cache,
                "test-lb-1",
                "192.168.1.100:80/tcp",
                "loadbalancer",
                {"test": "metadata"},
            )
            utils.store_id_mapping(
                cache,
                "test-lb-2",
                "192.168.1.101:443/tcp",
                "loadbalancer",
                {"another": "metadata"},
            )

            self.assertTrue(os.path.exists(temp_path))
            with open(temp_path) as f:
                data = json.load(f)
                self.assertIn("octavia_to_loxilb", data)
                self.assertEqual(len(data["octavia_to_loxilb"]), 2)

            cache2 = utils.create_id_mapping_cache(temp_path)
            self.assertEqual(len(cache2["octavia_to_loxilb"]), 2)
            self.assertEqual(
                cache2["octavia_to_loxilb"]["test-lb-1"], "192.168.1.100:80/tcp"
            )
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def test_recovery_on_operation_failure(self):
        """Test that get triggers store-backed recovery when a mapping is missing."""
        mock_services = [
            {
                "serviceArguments": {
                    "externalIP": "192.168.1.100",
                    "port": 80,
                    "protocol": "tcp",
                },
                "endpoints": [],
            }
        ]
        self.api_client.list_loadbalancers.return_value = mock_services
        self.api_client.get_loadbalancer.return_value = mock_services[0]

        expected_id = utils.generate_deterministic_id(
            "loadbalancer", external_ip="192.168.1.100", port=80, protocol="tcp"
        )

        result = self.driver.get(expected_id)

        stored_key = self.store.get_by_octavia_id(expected_id)
        self.assertEqual(stored_key, "192.168.1.100:80/tcp")
        self.assertEqual(result["id"], expected_id)

    def test_update_is_idempotent_no_integrity_error(self):
        """M1: calling update() twice on the same LB does not propagate IntegrityError."""
        # Seed an existing mapping so update() takes the modification path.
        self.store.insert_resource_mapping(
            octavia_id="lb-12345",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name=self.loxilb_service_key,
            vip="192.168.1.100",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )

        existing_service = {
            "serviceArguments": {
                "externalIP": "192.168.1.100",
                "port": 80,
                "protocol": "tcp",
                "name": "test-lb",
            },
            "endpoints": [],
        }
        self.api_client.get_loadbalancer.return_value = existing_service
        self.api_client.update_loadbalancer.return_value = {"status": "success"}

        updates = {"name": "renamed"}

        # Two consecutive updates must both complete without raising.
        self.driver.update(self.sample_loadbalancer, updates)
        self.driver.update(self.sample_loadbalancer, updates)

        # Mapping row still present exactly once.
        self.assertEqual(self.store.get_by_octavia_id("lb-12345"), self.loxilb_service_key)

    def test_multi_listener_update_touches_all_services(self):
        """WR-NEW-01: update() resolves per-listener composite keys.

        CR-03 made create()/delete() key each per-listener service on a
        composite "{lb_id}:{listener_id}" PK. update() previously looked up the
        BARE lb_id, which always missed for multi-listener LBs created
        post-CR-03 — degrading to a list-scan recovery, touching only one
        service, and writing a duplicate bare-id breadcrumb row. This test
        asserts update() now updates BOTH composite-keyed services via direct
        mapping lookups and writes no bare-lb_id breadcrumb row.
        """
        multi_lb = {
            "loadbalancer_id": "lb-multi",
            "id": "lb-multi",
            "project_id": "proj-1",
            "vip_address": "192.168.1.200",
            "listeners": [
                {"id": "lsnr-a", "protocol": "HTTP", "protocol_port": 80},
                {"id": "lsnr-b", "protocol": "HTTP", "protocol_port": 8080},
            ],
        }

        # Pre-seed both per-listener composite mappings (the post-CR-03 shape).
        self.store.insert_resource_mapping(
            octavia_id="lb-multi:lsnr-a",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name="192.168.1.200:80/tcp",
            vip="192.168.1.200",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )
        self.store.insert_resource_mapping(
            octavia_id="lb-multi:lsnr-b",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name="192.168.1.200:8080/tcp",
            vip="192.168.1.200",
            port=8080,
            loxilb_collapsed_protocol="tcp",
        )

        # Both services exist in LoxiLB.
        self.api_client.get_loadbalancer.return_value = {
            "serviceArguments": {
                "externalIP": "192.168.1.200",
                "port": 80,
                "protocol": "tcp",
            },
            "endpoints": [],
        }
        self.api_client.update_loadbalancer.return_value = {"status": "success"}

        self.driver.update(multi_lb, {"name": "renamed"})

        # Both per-listener services were updated via their composite keys.
        update_calls = self.api_client.update_loadbalancer.call_args_list
        updated_service_keys = {call.args[0] for call in update_calls}
        self.assertEqual(
            updated_service_keys,
            {"192.168.1.200:80/tcp", "192.168.1.200:8080/tcp"},
        )

        # No list-scan recovery was triggered (direct mapping lookups hit).
        self.api_client.list_loadbalancers.assert_not_called()

        # No duplicate bare-lb_id breadcrumb row was written; composite rows
        # remain intact.
        self.assertIsNone(self.store.get_by_octavia_id("lb-multi"))
        self.assertEqual(
            self.store.get_by_octavia_id("lb-multi:lsnr-a"), "192.168.1.200:80/tcp"
        )
        self.assertEqual(
            self.store.get_by_octavia_id("lb-multi:lsnr-b"),
            "192.168.1.200:8080/tcp",
        )


class _NativeIdStubAdapter:
    """Minimal version adapter exposing supports_gap (08-03 Task 3, D-07)."""

    def __init__(self, supported):
        self._supported = set(supported)

    def supports_gap(self, gap_id):
        return gap_id in self._supported


class TestLoadBalancerDriverNativeId(unittest.TestCase):
    """D-07 native-id / status — additive, capability-gated.

    Native opaque id is consumed ONLY when the active LoxiLB version advertises
    ``supports_gap("GAP-LX-001")``. ResourceMapper stays the SOLE id authority —
    a native id never overrides the octavia<->key mapping (Security T-08-06):

      - v6.0 (GAP-LX-001 == False): complete no-op (no read, no store write).
      - capability ON + no native-id persistence field (the v6.0 schema this
        phase): read the native id, emit exactly one ``loxilb:native-id ... not
        persisted`` line, continue (no raise, no schema write, no migration).
      - capability ON + a persistence field present: store additively WITHOUT
        replacing the ResourceMapper-owned value.
      - a conflicting native id never overrides ResourceMapper.
    """

    LOGGER = "octavia_loxilb_driver.driver.loadbalancer_driver"

    def setUp(self):
        self.config = mock.MagicMock()
        self.config.nat_mode = None
        self.config.vip_mode = "l2_aap"
        self.api_client = mock.MagicMock()

        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.store = ResourceMappingStore(session_factory=self.Session)

        self.driver = loadbalancer_driver.LoadBalancerDriver(
            self.api_client, self.store, self.config
        )

        self.lb = {
            "loadbalancer_id": "lb-nid",
            "id": "lb-nid",
            "project_id": "proj-1",
            "vip_address": "192.168.1.70",
            "listeners": [
                {"id": "lsnr-a", "protocol": "HTTP", "protocol_port": 80},
            ],
        }
        self.service_key = "192.168.1.70:80/tcp"
        self.mapping_key = "lb-nid:lsnr-a"

    def tearDown(self):
        self.engine.dispose()

    def _native_get_response(self, external_ip="192.168.1.70", oid="nid-abc"):
        return {
            "serviceArguments": {
                "externalIP": external_ip,
                "port": 80,
                "protocol": "tcp",
                "name": "octavia-lb-nid",
                "oid": oid,
            },
            "endpoints": [],
        }

    def test_v60_performs_no_native_id_store(self):
        """v6.0 (GAP-LX-001 OFF) is a complete no-op — no native-id store."""
        self.api_client.version_adapter = _NativeIdStubAdapter(
            {"GAP-LX-002", "GAP-LX-015"}
        )
        self.store.set_native_id = mock.MagicMock()
        self.api_client.get_loadbalancer.side_effect = (
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-nid"
            )
        )
        self.api_client.create_loadbalancer.return_value = {"status": "ok"}

        self.driver.create(self.lb)

        self.store.set_native_id.assert_not_called()
        self.assertEqual(
            self.store.get_by_octavia_id(self.mapping_key), self.service_key
        )

    def test_capability_on_no_field_logs_once_and_continues(self):
        """Capability ON + no persistence field: one log line, no raise/write."""
        self.assertFalse(hasattr(self.store, "set_native_id"))
        self.api_client.version_adapter = _NativeIdStubAdapter({"GAP-LX-001"})
        self.api_client.get_loadbalancer.side_effect = [
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-nid"
            ),
            self._native_get_response(),
        ]
        self.api_client.create_loadbalancer.return_value = {"status": "ok"}

        with self.assertLogs(self.LOGGER, level=logging.INFO) as cm:
            self.driver.create(self.lb)  # must NOT raise

        native_lines = [
            r for r in cm.output
            if "loxilb:native-id" in r and "not persisted" in r
        ]
        self.assertEqual(
            len(native_lines), 1, f"expected one native-id log: {cm.output}"
        )
        self.assertEqual(
            self.store.get_by_octavia_id(self.mapping_key), self.service_key
        )

    def test_capability_on_with_field_stores_additively(self):
        """Capability ON + persistence field: additive store, mapping unchanged."""
        self.api_client.version_adapter = _NativeIdStubAdapter({"GAP-LX-001"})
        self.store.set_native_id = mock.MagicMock()
        self.api_client.get_loadbalancer.side_effect = [
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-nid"
            ),
            self._native_get_response(oid="nid-abc123"),
        ]
        self.api_client.create_loadbalancer.return_value = {"status": "ok"}

        self.driver.create(self.lb)

        self.store.set_native_id.assert_called_once()
        call = self.store.set_native_id.call_args
        self.assertIn(
            "nid-abc123", call.args + tuple(call.kwargs.values())
        )
        self.assertEqual(
            self.store.get_by_octavia_id(self.mapping_key), self.service_key
        )

    def test_conflicting_native_id_does_not_override_mapping(self):
        """Security T-08-06: a spoofed native id never overrides ResourceMapper."""
        self.api_client.version_adapter = _NativeIdStubAdapter({"GAP-LX-001"})
        self.store.set_native_id = mock.MagicMock()
        self.api_client.get_loadbalancer.side_effect = [
            exceptions.LoxiLBResourceNotFoundException(
                resource_type="loadbalancer", resource_id="lb-nid"
            ),
            self._native_get_response(external_ip="9.9.9.9", oid="evil-id"),
        ]
        self.api_client.create_loadbalancer.return_value = {"status": "ok"}

        self.driver.create(self.lb)

        # The authoritative octavia<->key mapping is the driver-computed key,
        # NOT anything derived from the (untrusted) native GET response.
        self.assertEqual(
            self.store.get_by_octavia_id(self.mapping_key), self.service_key
        )


if __name__ == "__main__":
    unittest.main()
