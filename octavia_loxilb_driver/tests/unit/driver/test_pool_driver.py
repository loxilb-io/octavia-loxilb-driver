"""Unit tests for Pool driver (ARCH-02/EXT-01: real-SQLite ResourceMappingStore).

Crash sites M3 and B3 closed in Plan 04-08: the PoolDriver no longer calls
``resource_mapper.loadbalancer_to_loxilb`` or touches the legacy in-memory
mapping cache. These tests pass a real in-memory SQLite ``ResourceMappingStore``
as the ``resource_mapper`` and assert mapping state directly via
``store.get_by_octavia_id``.
"""

import unittest
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError  # noqa: F401 (assertion context)
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.db.models import Base, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver import pool_driver


class TestPoolDriver(unittest.TestCase):
    """Test Pool driver functionality against a real SQLite store."""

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

        self.driver = pool_driver.PoolDriver(
            self.api_client, self.resource_mapper, self.config
        )

        # Sample test data
        self.sample_pool = {
            "id": "pool-12345",
            "name": "test-pool",
            "description": "Test pool for unit tests",
            "protocol": "HTTP",
            "lb_algorithm": "ROUND_ROBIN",
            "session_persistence": None,
            "admin_state_up": True,
            "listener_id": "listener-67890",
            "loadbalancer_id": "lb-abcdef",
            "members": [
                {
                    "id": "member-1",
                    "address": "10.0.0.10",
                    "protocol_port": 8080,
                    "weight": 1,
                    "admin_state_up": True,
                },
                {
                    "id": "member-2",
                    "address": "10.0.0.11",
                    "protocol_port": 8080,
                    "weight": 1,
                    "admin_state_up": True,
                },
            ],
        }

    def tearDown(self):
        self.engine.dispose()

    def _insert(self, octavia_id, service_name, resource_type="pool"):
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

    def test_create_stores_pool_metadata(self):
        """create() stores a pool mapping row keyed pool-<id>."""
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        result = self.driver.create(self.sample_pool)

        # Mapping persisted with service_name == "pool-pool-12345"
        stored_key = self.store.get_by_octavia_id("pool-12345")
        self.assertEqual(stored_key, "pool-pool-12345")

        self.assertEqual(result["status"]["id"], "pool-12345")
        self.assertEqual(result["status"]["provisioning_status"], "ACTIVE")

    def test_create_with_validation_error(self):
        """create() with invalid protocol raises validation error."""
        invalid_pool = {
            "id": "pool-invalid",
            "protocol": "INVALID_PROTOCOL",
            "lb_algorithm": "ROUND_ROBIN",
        }

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver.create(invalid_pool)

        self.assertIn("Unsupported pool protocol", str(context.exception))

    def test_update_modifies_metadata(self):
        """update() keeps the mapping row alive (config persists in Octavia DB)."""
        self._insert("pool-12345", "pool-pool-12345")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        updates = {"name": "updated-pool", "lb_algorithm": "LEAST_CONNECTIONS"}
        result = self.driver.update(self.sample_pool, updates)

        # Mapping row still present after update
        self.assertEqual(self.store.get_by_octavia_id("pool-12345"), "pool-pool-12345")
        self.assertEqual(result["status"]["provisioning_status"], "ACTIVE")

    def test_update_admin_state_down(self):
        """update() with admin_state_up=False reports OFFLINE; row stays."""
        self._insert("pool-12345", "pool-pool-12345")

        updates = {"admin_state_up": False}
        result = self.driver.update(self.sample_pool, updates)

        self.assertEqual(self.store.get_by_octavia_id("pool-12345"), "pool-pool-12345")
        self.assertEqual(result["status"]["operating_status"], "OFFLINE")

    def test_delete_removes_metadata(self):
        """delete() removes the pool mapping row."""
        self._insert("pool-12345", "pool-pool-12345")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        result = self.driver.delete(self.sample_pool)

        self.assertIsNone(self.store.get_by_octavia_id("pool-12345"))
        self.assertEqual(result["status"]["provisioning_status"], "DELETED")

    def test_delete_nonexistent_pool(self):
        """delete() is idempotent when no mapping exists."""
        result = self.driver.delete(self.sample_pool)

        self.assertEqual(result["status"]["provisioning_status"], "DELETED")

    def test_delete_with_pool_object_does_not_raise_not_a_mapping(self):
        """Bug #45 (same latent pattern as update()): delete() must accept a Pool OBJECT.

        When a listener is associated and both metadata dicts are passed, delete()
        builds ``empty_pool = {**pool, "members": []}`` to clear the pool's
        endpoints from the LoxiLB service. The full pool-DELETE flow passes a
        server-side Octavia ``Pool`` data_model OBJECT (attribute access, not a
        dict), so a bare ``{**pool, ...}`` raises
        ``TypeError: 'Pool' object is not a mapping``. delete() must normalize
        the object to a dict (type_utils.to_dict) before merging.
        """
        self._insert("pool-del-obj", "pool-pool-del-obj")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        class _PoolObj:
            def __init__(self, data):
                self.__dict__.update(data)

            def to_dict(self, **kwargs):
                return dict(self.__dict__)

        pool_obj = _PoolObj(
            {
                "id": "pool-del-obj",
                "name": "obj-pool",
                "protocol": "HTTP",
                "lb_algorithm": "ROUND_ROBIN",
                "admin_state_up": True,
                "listener_id": "listener-67890",
                "loadbalancer_id": "lb-abcdef",
                "members": [],
            }
        )
        listener_metadata = {
            "id": "listener-67890",
            "protocol": "HTTP",
            "protocol_port": 80,
        }
        loadbalancer_metadata = {"id": "lb-abcdef", "vip_ip": "192.168.1.100"}

        # Must reach the empty_pool merge (listener_id + both metadata present)
        # without raising "Pool object is not a mapping".
        result = self.driver.delete(
            pool_obj, listener_metadata, loadbalancer_metadata
        )

        self.assertEqual(result["status"]["provisioning_status"], "DELETED")
        self.assertIsNone(self.store.get_by_octavia_id("pool-del-obj"))

    def test_get_pool_from_metadata(self):
        """get() returns an Octavia pool dict when a mapping row exists."""
        self._insert("pool-12345", "pool-pool-12345")

        result = self.driver.get("pool-12345")

        # Store carries no metadata blob; get() returns mapping existence + defaults.
        self.assertEqual(result["id"], "pool-12345")
        self.assertEqual(result["provisioning_status"], "ACTIVE")
        self.assertIn("lb_algorithm", result)
        self.assertIn("members", result)

    def test_get_nonexistent_pool(self):
        """get() raises when no mapping row exists."""
        with self.assertRaises(exceptions.LoxiLBResourceNotFoundException):
            self.driver.get("nonexistent-pool")

    def test_get_all_pools(self):
        """get_all() returns an empty list (L1: store has no per-type enumeration)."""
        for i in range(3):
            self._insert(f"pool-{i}", f"pool-pool-{i}")

        result = self.driver.get_all()

        # L1 NOTE: pools are not enumerated from the store; Octavia DB is authoritative.
        self.assertEqual(result, [])

    def test_validate_pool_config_success(self):
        """_validate_pool_config passes a valid pool."""
        valid_pool = {
            "id": "pool-valid",
            "protocol": "HTTP",
            "lb_algorithm": "ROUND_ROBIN",
        }
        self.driver._validate_pool_config(valid_pool)

    def test_validate_pool_config_missing_fields(self):
        """_validate_pool_config flags missing required fields."""
        invalid_pool = {}

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_pool_config(invalid_pool)

        errors = str(context.exception)
        self.assertIn("Pool ID is required", errors)
        self.assertIn("Pool protocol is required", errors)

    def test_validate_pool_config_invalid_algorithm(self):
        """_validate_pool_config flags an unsupported algorithm."""
        invalid_pool = {
            "id": "pool-invalid",
            "protocol": "HTTP",
            "lb_algorithm": "INVALID_ALGORITHM",
        }

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_pool_config(invalid_pool)

        self.assertIn("Unsupported load balancing algorithm", str(context.exception))

    def test_validate_pool_config_invalid_session_persistence(self):
        """_validate_pool_config flags invalid session persistence."""
        invalid_pool = {
            "id": "pool-invalid",
            "protocol": "HTTP",
            "lb_algorithm": "ROUND_ROBIN",
            "session_persistence": {"type": "INVALID_TYPE"},
        }

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_pool_config(invalid_pool)

        self.assertIn("Unsupported session persistence type", str(context.exception))

    def test_update_pool_metadata_tracks_timestamp(self):
        """_update_pool_metadata keeps the mapping row alive (idempotent)."""
        self._insert("pool-12345", "pool-pool-12345")

        # Idempotent re-mark — must not raise and must keep the row.
        self.driver._update_pool_metadata("pool-12345", {"pool_name": "new-name"})

        self.assertEqual(self.store.get_by_octavia_id("pool-12345"), "pool-pool-12345")

    def test_update_listener_service_for_pool(self):
        """_update_listener_service_for_pool calls the LoxiLB API client."""
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        listener_metadata = {
            "id": "listener-67890",
            "protocol": "tcp",
            "port": 80,
        }
        loadbalancer_metadata = {"id": "lb-abcdef", "vip_ip": "192.168.1.100"}
        pool_with_listener = {**self.sample_pool, "listener_id": "listener-67890"}

        self.driver._update_listener_service_for_pool(
            pool_with_listener, listener_metadata, loadbalancer_metadata
        )

        self.api_client.create_loadbalancer.assert_called_once()

    def test_update_listener_service_no_listener(self):
        """_update_listener_service_for_pool no-ops without a listener."""
        pool_without_listener = {**self.sample_pool, "listener_id": None}

        self.driver._update_listener_service_for_pool(pool_without_listener)

        self.api_client.create_loadbalancer.assert_not_called()

    def test_create_updates_existing_pool(self):
        """create() on an existing mapping delegates to update()."""
        self._insert("pool-12345", "pool-pool-12345")

        with mock.patch.object(self.driver, "update") as mock_update:
            mock_update.return_value = {"status": {"id": "pool-12345"}}

            self.driver.create(self.sample_pool)

            mock_update.assert_called_once_with(self.sample_pool, {})

    def test_update_with_pool_object_does_not_raise_not_a_mapping(self):
        """Bug #45 regression: update() must accept a Pool data_model OBJECT.

        The full pool-UPDATE flow (controller_worker.update_pool) passes a
        server-side Octavia ``Pool`` data_model object (attribute access, NOT a
        dict) as ``old_pool``. The previous merge ``{**old_pool, **updates}``
        raised ``TypeError: 'Pool' object is not a mapping`` (re-wrapped as
        LoxiLBOperationException → LoxiLBAPIException at loxilb_tasks.py:439),
        breaking every PoolScenarioTest CRUD in the live gate. update() must
        normalize the object to a dict before merging.
        """
        self._insert("pool-obj-1", "pool-pool-obj-1")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        # Octavia data_model-style object: attribute access + to_dict().
        class _PoolObj:
            def __init__(self, data):
                self.__dict__.update(data)

            def to_dict(self, **kwargs):
                return dict(self.__dict__)

        pool_obj = _PoolObj(
            {
                "id": "pool-obj-1",
                "name": "obj-pool",
                "protocol": "HTTP",
                "lb_algorithm": "ROUND_ROBIN",
                "session_persistence": None,
                "admin_state_up": True,
                "listener_id": "listener-67890",
                "loadbalancer_id": "lb-abcdef",
                "members": [],
            }
        )

        updates = {"lb_algorithm": "LEAST_CONNECTIONS"}
        result = self.driver.update(pool_obj, updates)

        self.assertEqual(result["status"]["id"], "pool-obj-1")
        self.assertEqual(result["status"]["provisioning_status"], "ACTIVE")
        self.assertEqual(
            self.store.get_by_octavia_id("pool-obj-1"), "pool-pool-obj-1"
        )

    def test_update_with_pool_object_no_to_dict(self):
        """update() also tolerates a plain attribute-only object (no to_dict)."""
        self._insert("pool-obj-2", "pool-pool-obj-2")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        class _BarePool:
            id = "pool-obj-2"
            name = "bare-pool"
            protocol = "HTTP"
            lb_algorithm = "ROUND_ROBIN"
            session_persistence = None
            admin_state_up = True
            listener_id = "listener-67890"
            loadbalancer_id = "lb-abcdef"
            members = []

        result = self.driver.update(_BarePool(), {"name": "renamed"})

        self.assertEqual(result["status"]["id"], "pool-obj-2")
        self.assertEqual(result["status"]["provisioning_status"], "ACTIVE")

    def test_update_idempotent_no_integrity_error(self):
        """M1: calling update() twice on the same pool must not raise IntegrityError."""
        self._insert("pool-12345", "pool-pool-12345")
        self.api_client.create_loadbalancer.return_value = {"status": "success"}

        updates = {"name": "v1"}
        # Two consecutive updates exercise the idempotent re-insert path.
        self.driver.update(self.sample_pool, updates)
        self.driver.update(self.sample_pool, {"name": "v2"})

        # Row still present, no exception propagated.
        self.assertEqual(self.store.get_by_octavia_id("pool-12345"), "pool-pool-12345")


if __name__ == "__main__":
    unittest.main()
