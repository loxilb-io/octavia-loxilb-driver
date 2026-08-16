"""ResourceMappingStore VIP query helper tests — Phase 4 Plan 01 Task 2.

Tests cover:
  - query_by_vip_port_proto: EXT-04 collision-detection read helper
  - list_all_lb_mappings: heartbeat LB enumeration helper
  - _make_service_name: D-05 traceability naming helper
"""

import unittest
from unittest.mock import MagicMock

from octavia_loxilb_driver.common.utils import _make_service_name
from octavia_loxilb_driver.db.store import ResourceMappingStore


def _make_mock_row(**kwargs):
    """Build a minimal mock that quacks like LoxiLBResourceMapping."""
    row = MagicMock()
    for k, v in kwargs.items():
        setattr(row, k, v)
    return row


def _make_store_with_execute(return_value):
    """Return a (store, mock_session) pair where session.execute chain returns return_value.

    The SQLAlchemy execute chain used inside the two new query methods is:
      session.execute(stmt).scalars().all()       <- list_all_lb_mappings
      session.execute(stmt).scalars().first()     <- query_by_vip_port_proto

    We chain mocks so any of these terminal calls returns return_value.
    """
    mock_session = MagicMock()
    scalars_mock = MagicMock()
    scalars_mock.first.return_value = return_value
    scalars_mock.all.return_value = return_value
    mock_session.execute.return_value.scalars.return_value = scalars_mock

    store = ResourceMappingStore(session_factory=lambda: mock_session)
    return store, mock_session


class TestResourceMappingStoreVipQuery(unittest.TestCase):
    """Tests for ResourceMappingStore.query_by_vip_port_proto and list_all_lb_mappings."""

    # -----------------------------------------------------------------------
    # query_by_vip_port_proto tests
    # -----------------------------------------------------------------------

    def test_query_by_vip_port_proto_found(self):
        """Test 1: returns the matching row when vip/port/proto match."""
        expected_row = _make_mock_row(
            vip="192.168.1.10", port=80, loxilb_collapsed_protocol="tcp"
        )
        store, mock_session = _make_store_with_execute(expected_row)

        result = store.query_by_vip_port_proto("192.168.1.10", 80, "tcp")

        self.assertIs(result, expected_row)
        # Session must have been used and closed
        mock_session.execute.assert_called_once()
        mock_session.close.assert_called_once()

    def test_query_by_vip_port_proto_not_found(self):
        """Test 2: returns None when no rows match."""
        store, mock_session = _make_store_with_execute(None)

        result = store.query_by_vip_port_proto("10.0.0.1", 443, "tcp")

        self.assertIsNone(result)
        mock_session.close.assert_called_once()

    def test_query_by_vip_port_proto_limit_one(self):
        """Test 3: uses .first() (limit-one) even when multiple rows would share the same vip."""
        # We verify that .scalars().first() is called (not .all())
        mock_session = MagicMock()
        scalars_mock = MagicMock()
        first_row = _make_mock_row(vip="192.168.1.10", port=80, loxilb_collapsed_protocol="tcp")
        scalars_mock.first.return_value = first_row
        mock_session.execute.return_value.scalars.return_value = scalars_mock

        store = ResourceMappingStore(session_factory=lambda: mock_session)
        result = store.query_by_vip_port_proto("192.168.1.10", 80, "tcp")

        self.assertIs(result, first_row)
        scalars_mock.first.assert_called_once()
        # .all() must NOT have been called
        scalars_mock.all.assert_not_called()
        mock_session.close.assert_called_once()

    # -----------------------------------------------------------------------
    # list_all_lb_mappings tests
    # -----------------------------------------------------------------------

    def test_list_all_lb_mappings_returns_lb_rows(self):
        """Test 4: returns only rows where octavia_resource_type == 'loadbalancer'."""
        lb_row1 = _make_mock_row(
            octavia_id="lb-uuid-1", octavia_resource_type="loadbalancer"
        )
        lb_row2 = _make_mock_row(
            octavia_id="lb-uuid-2", octavia_resource_type="loadbalancer"
        )
        store, mock_session = _make_store_with_execute([lb_row1, lb_row2])

        result = store.list_all_lb_mappings()

        self.assertEqual(len(result), 2)
        self.assertIn(lb_row1, result)
        self.assertIn(lb_row2, result)
        mock_session.close.assert_called_once()

    def test_list_all_lb_mappings_empty(self):
        """Test 5: returns empty list when no loadbalancer rows exist."""
        store, mock_session = _make_store_with_execute([])

        result = store.list_all_lb_mappings()

        self.assertEqual(result, [])
        mock_session.close.assert_called_once()

    # -----------------------------------------------------------------------
    # _make_service_name tests (no mocking needed — pure function)
    # -----------------------------------------------------------------------

    def test_make_service_name_basic(self):
        """Test 6: _make_service_name('p', 'l') == 'loxilb_p_l'."""
        self.assertEqual(_make_service_name("p", "l"), "loxilb_p_l")

    def test_make_service_name_with_suffix(self):
        """Test 7: _make_service_name('p', 'l', 'listener') == 'loxilb_p_l_listener'."""
        self.assertEqual(_make_service_name("p", "l", "listener"), "loxilb_p_l_listener")

    def test_make_service_name_uuid_length(self):
        """Test 8: _make_service_name with 36-char UUIDs produces string <= 255 chars."""
        import uuid

        project_id = str(uuid.uuid4())   # 36 chars
        lb_id = str(uuid.uuid4())        # 36 chars
        result = _make_service_name(project_id, lb_id)
        self.assertLessEqual(len(result), 255)
        # Also check the suffix variant stays within bounds
        result_with_suffix = _make_service_name(project_id, lb_id, "listener")
        self.assertLessEqual(len(result_with_suffix), 255)


class TestGetByOctaviaIdDetachedRegression(unittest.TestCase):
    """Real-SQLite regression for CR-NEW-01.

    get_by_octavia_id originally returned the ORM row, then closed its
    session. With SQLAlchemy's default expire_on_commit, reading any non-PK
    column (e.g. service_name) on the returned, now-detached row raised
    DetachedInstanceError. A mock session cannot reproduce this — only a real
    session with expire-on-close can. The fix returns the scalar service_name
    read while the session is still open.
    """

    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from octavia_loxilb_driver.db.models import Base

        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        # expire_on_commit=True is the default and is what triggers the bug.
        self.Session = sessionmaker(bind=self.engine)
        self.store = ResourceMappingStore(session_factory=self.Session)

    def tearDown(self):
        self.engine.dispose()

    def _insert(self, octavia_id, service_name):
        from octavia_loxilb_driver.db.models import LoxiLBResourceMapping

        session = self.Session()
        try:
            session.add(
                LoxiLBResourceMapping(
                    octavia_id=octavia_id,
                    project_id="proj-1",
                    octavia_resource_type="loadbalancer",
                    service_name=service_name,
                )
            )
            session.commit()
        finally:
            session.close()

    def test_get_by_octavia_id_returns_service_name_after_close(self):
        """Returns the service_name string usable after the session closed."""
        self._insert("lb-uuid-1", "loxilb_proj-1_lb-uuid-1")

        result = self.store.get_by_octavia_id("lb-uuid-1")

        # Must be the scalar service_name (not a detached ORM row). Accessing
        # this value must not raise DetachedInstanceError.
        self.assertEqual(result, "loxilb_proj-1_lb-uuid-1")
        self.assertIsInstance(result, str)

    def test_get_by_octavia_id_returns_none_when_missing(self):
        """Returns None when no mapping row exists for the UUID."""
        self.assertIsNone(self.store.get_by_octavia_id("does-not-exist"))

    # ---------------------------------------------------- #42 member listing

    def test_list_all_member_mappings_returns_rows(self):
        """#42: list_all_member_mappings returns the member-mapping rows for
        per-member heartbeat feedback (member_id + endpoint_ip usable after close)."""
        self.store.insert_member_mapping(
            member_id="m1",
            octavia_pool_id="pool-1",
            service_name="member-m1",
            endpoint_ip="10.2.1.91",
            target_port=81,
        )
        self.store.insert_member_mapping(
            member_id="m2",
            octavia_pool_id="pool-1",
            service_name="member-m2",
            endpoint_ip="10.2.2.242",
            target_port=81,
        )
        rows = self.store.list_all_member_mappings()
        ips = sorted(r.endpoint_ip for r in rows)
        ids = sorted(r.member_id for r in rows)
        self.assertEqual(ips, ["10.2.1.91", "10.2.2.242"])
        self.assertEqual(ids, ["m1", "m2"])

    def test_list_all_member_mappings_empty(self):
        """#42: returns an empty list when no member mappings exist."""
        self.assertEqual(self.store.list_all_member_mappings(), [])


if __name__ == "__main__":
    unittest.main()
