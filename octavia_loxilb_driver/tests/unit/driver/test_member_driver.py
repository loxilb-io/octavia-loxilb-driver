"""Unit tests for Member driver (Plan 04-09: B3 + M3 closure).

Crash sites B3 and M3 closed in Plan 04-09: MemberDriver no longer touches the
legacy in-memory mapping dict and no longer calls
``resource_mapper.loadbalancer_to_loxilb``. These tests pass a real in-memory
SQLite ``ResourceMappingStore`` as the ``resource_mapper`` and assert mapping
state directly via ``store.get_by_octavia_id``.
"""

import unittest
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.common import exceptions
from octavia_loxilb_driver.db.models import Base, LoxiLBResourceMapping
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver import member_driver


class TestMemberDriver(unittest.TestCase):
    """Test Member driver functionality against a real SQLite store."""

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

        self.driver = member_driver.MemberDriver(
            self.api_client, self.resource_mapper, self.config
        )

        self.sample_member = {
            "id": "member-12345",
            "name": "test-member",
            "address": "10.0.0.10",
            "protocol_port": 8080,
            "weight": 1,
            "admin_state_up": True,
            "monitor_address": "10.0.0.10",
            "monitor_port": 8080,
            "subnet_id": "subnet-67890",
            "pool_id": "pool-abcdef",
            "backup": False,
        }

    def tearDown(self):
        self.engine.dispose()

    def _insert(self, octavia_id, service_name, resource_type="member"):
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

    def test_create_stores_member_metadata(self):
        """create() persists a member mapping row resolvable by get_by_octavia_id."""
        result = self.driver.create(self.sample_member)

        self.assertEqual(result, "member-12345")
        # Mapping persisted with service_name == "member-member-12345".
        self.assertEqual(
            self.store.get_by_octavia_id("member-12345"), "member-member-12345"
        )

    def test_create_updates_existing_member(self):
        """create() routes to update() when a mapping already exists (idempotency)."""
        self._insert("member-12345", "member-member-12345")

        result = self.driver.create(self.sample_member)

        self.assertEqual(result, "member-12345")
        # No duplicate row — the single mapping remains resolvable.
        self.assertEqual(
            self.store.get_by_octavia_id("member-12345"), "member-member-12345"
        )

    def test_create_with_validation_error(self):
        """create() with missing required fields raises a validation error."""
        invalid_member = {"id": "member-invalid"}

        with self.assertRaises(exceptions.LoxiLBValidationException):
            self.driver.create(invalid_member)

    def test_create_no_resource_mapper_raises(self):
        """create() with a None resource_mapper raises a config exception (ARCH-02)."""
        driver = member_driver.MemberDriver(self.api_client, None, self.config)
        with self.assertRaises(exceptions.LoxiLBConfigurationException):
            driver.create(self.sample_member)

    # ------------------------------------------------------------------ update

    def test_update_modifies_metadata(self):
        """update() keeps the mapping row alive (config persists in Octavia DB)."""
        self.driver.create(self.sample_member)

        result = self.driver.update(self.sample_member, {"weight": 5})

        self.assertEqual(result, "member-12345")
        self.assertEqual(
            self.store.get_by_octavia_id("member-12345"), "member-member-12345"
        )

    def test_update_admin_state_down(self):
        """update() with admin_state_up=False still returns the member id."""
        self.driver.create(self.sample_member)

        result = self.driver.update(self.sample_member, {"admin_state_up": False})

        self.assertEqual(result, "member-12345")

    def test_update_missing_mapping_creates_member(self):
        """update() with no existing mapping falls through to create()."""
        result = self.driver.update(self.sample_member, {"weight": 3})

        self.assertEqual(result, "member-12345")
        self.assertIsNotNone(self.store.get_by_octavia_id("member-12345"))

    def test_update_pool_service_for_member_change(self):
        """create() best-effort service update does not raise without LB context."""
        # No loadbalancer/listener context → best-effort no-op (B3/M3).
        self.driver.create(self.sample_member)
        # create_loadbalancer is NOT called without full LB context.
        self.api_client.create_loadbalancer.assert_not_called()

    # ------------------------------------------------------------------ delete

    def test_delete_removes_metadata(self):
        """delete() removes the member mapping row."""
        self.driver.create(self.sample_member)
        self.assertIsNotNone(self.store.get_by_octavia_id("member-12345"))

        result = self.driver.delete(self.sample_member)

        self.assertEqual(result, "member-12345")
        self.assertIsNone(self.store.get_by_octavia_id("member-12345"))

    def test_delete_nonexistent_member(self):
        """delete() is idempotent when no mapping exists."""
        result = self.driver.delete(self.sample_member)

        self.assertEqual(result, "member-12345")
        self.assertIsNone(self.store.get_by_octavia_id("member-12345"))

    # --------------------------------------------------------------------- get

    def test_get_member_from_metadata(self):
        """get() returns an Octavia member dict when a mapping row exists."""
        self._insert("member-12345", "member-member-12345")

        member_data = self.driver.get("member-12345")

        # Store carries no metadata blob; get() returns mapping existence + defaults.
        self.assertEqual(member_data["id"], "member-12345")
        self.assertEqual(member_data["provisioning_status"], "ACTIVE")

    def test_get_nonexistent_member(self):
        """get() raises when no mapping row exists."""
        with self.assertRaises(exceptions.LoxiLBResourceNotFoundException):
            self.driver.get("nonexistent-member")

    def test_get_all_members_empty(self):
        """get_all() returns an empty list (L1: store has no per-type enum)."""
        for i in range(3):
            self._insert(f"member-{i}", f"member-member-{i}")

        result = self.driver.get_all()

        # L1 NOTE: members are not enumerated from the store; Octavia DB is authoritative.
        self.assertEqual(result, [])

    # ---------------------------------------------------------------- validate

    def test_validate_member_config_success(self):
        """_validate_member_config passes a valid member."""
        self.driver._validate_member_config(self.sample_member)

    def test_validate_member_config_missing_fields(self):
        """_validate_member_config flags missing required fields."""
        invalid_member = {"id": "member-invalid"}

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_member_config(invalid_member)

        errors = str(context.exception)
        self.assertIn("Member address is required", errors)
        self.assertIn("Member protocol port is required", errors)

    def test_validate_member_config_invalid_ip(self):
        """_validate_member_config flags an invalid IP address."""
        invalid_member = self.sample_member.copy()
        invalid_member["address"] = "invalid-ip"

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_member_config(invalid_member)

        self.assertIn("Invalid IP address format", str(context.exception))

    def test_validate_member_config_invalid_port(self):
        """_validate_member_config flags an out-of-range port."""
        invalid_member = self.sample_member.copy()
        invalid_member["protocol_port"] = 70000

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_member_config(invalid_member)

        self.assertIn("Protocol port must be between 1 and 65535", str(context.exception))

    def test_validate_member_config_invalid_weight(self):
        """_validate_member_config flags an out-of-range weight."""
        invalid_member = self.sample_member.copy()
        invalid_member["weight"] = 300

        with self.assertRaises(exceptions.LoxiLBValidationException) as context:
            self.driver._validate_member_config(invalid_member)

        self.assertIn("Weight must be between 0 and 256", str(context.exception))

    # ------------------------------------------------- coordination / endpoint

    def test_create_records_member_mapping(self):
        """create() records the member→pool endpoint mapping (insert_member_mapping)."""
        self.driver.create(self.sample_member)

        # The member mapping row is queryable via the member_mapping table.
        from octavia_loxilb_driver.db.models import LoxiLBMemberMapping

        session = self.Session()
        try:
            row = session.get(LoxiLBMemberMapping, "member-12345")
            self.assertIsNotNone(row)
            self.assertEqual(row.octavia_pool_id, "pool-abcdef")
        finally:
            session.close()

    def test_pool_lookup_via_store(self):
        """A member can look up its pool's service_name via the store (coordination)."""
        self._insert("pool-abcdef", "pool-pool-abcdef", resource_type="pool")
        self.assertEqual(
            self.store.get_by_octavia_id("pool-abcdef"), "pool-pool-abcdef"
        )


if __name__ == "__main__":
    unittest.main()
