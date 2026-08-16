# octavia_loxilb_driver/tests/unit/schema/test_octavia_lib_adapter.py

"""Regression tests: intent models accept REAL octavia-lib data-model objects.

Phase-02 intent models were unit-tested only against clean dicts; the live
c5.metal gate (2026-06-01) proved that the actual octavia-lib provider objects
differ from that contract (PK named ``<resource>_id`` not ``id``; unprovided
optionals are the ``Unset`` sentinel; the object carries a superset of fields).
EVERY loxilb create failed at ``model_validate``. These tests pin the
``from_octavia`` adapter against genuine ``octavia_lib`` objects so the contract
mismatch cannot silently regress.
"""

import unittest

try:
    from octavia_lib.api.drivers import data_models as dm

    _HAVE_LIB = True
except Exception:  # pragma: no cover - octavia_lib always present in gate env
    _HAVE_LIB = False

from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool


@unittest.skipUnless(_HAVE_LIB, "octavia_lib not importable")
class TestOctaviaLibAdapter(unittest.TestCase):
    """from_octavia() must accept octavia_lib data-model objects (live contract)."""

    def test_loadbalancer_minimal_unset_fields(self):
        """The exact shape that failed live: PK=loadbalancer_id, optionals Unset."""
        lb = dm.LoadBalancer(
            loadbalancer_id="abc-123",
            project_id="p1",
            vip_address="10.0.0.5",
            name="lb1",
            admin_state_up=True,
        )
        intent = LoadBalancer.from_octavia(lb)
        self.assertEqual(intent.id, "abc-123")
        self.assertEqual(str(intent.vip_address), "10.0.0.5")
        # Unset description/availability_zone/additional_vips/listeners must fall
        # back to the intent defaults, NOT raise.
        self.assertIsNone(intent.description)
        self.assertEqual(intent.listeners, [])
        self.assertEqual(intent.additional_vips, [])

    def test_loadbalancer_nested_listener(self):
        """Nested listener PK (listener_id) is renamed during recursion."""
        lb = dm.LoadBalancer(
            loadbalancer_id="lb-2",
            project_id="p",
            vip_address="10.0.0.6",
            listeners=[
                dm.Listener(
                    listener_id="lis-1",
                    protocol="TCP",
                    protocol_port=80,
                    project_id="p",
                )
            ],
        )
        intent = LoadBalancer.from_octavia(lb)
        self.assertEqual(intent.listeners[0].id, "lis-1")
        self.assertEqual(intent.listeners[0].protocol, "TCP")

    def test_member_preserves_pool_id_fk(self):
        """Member PK (member_id) -> id, but its pool_id FK is preserved."""
        m = dm.Member(
            member_id="m-1",
            pool_id="pool-9",
            project_id="p",
            address="10.0.0.10",
            protocol_port=8080,
        )
        intent = Member.from_octavia(m)
        self.assertEqual(intent.id, "m-1")
        self.assertEqual(intent.pool_id, "pool-9")

    def test_healthmonitor_preserves_pool_id_fk(self):
        hm = dm.HealthMonitor(
            healthmonitor_id="hm-1",
            pool_id="pool-9",
            project_id="p",
            type="TCP",
            delay=5,
            timeout=3,
            max_retries=3,
        )
        intent = HealthMonitor.from_octavia(hm)
        self.assertEqual(intent.id, "hm-1")
        self.assertEqual(intent.pool_id, "pool-9")

    def test_pool_with_members_and_hm(self):
        pool = dm.Pool(
            pool_id="pool-1",
            project_id="p",
            protocol="TCP",
            lb_algorithm="ROUND_ROBIN",
            members=[
                dm.Member(
                    member_id="m-1",
                    pool_id="pool-1",
                    project_id="p",
                    address="10.0.0.11",
                    protocol_port=80,
                )
            ],
        )
        intent = Pool.from_octavia(pool)
        self.assertEqual(intent.id, "pool-1")
        self.assertEqual(intent.members[0].id, "m-1")

    def test_dict_input_still_works(self):
        """from_octavia must also accept the clean-dict path (controller worker)."""
        intent = LoadBalancer.from_octavia(
            {
                "id": "dict-1",
                "project_id": "p",
                "vip_address": "10.0.0.7",
            }
        )
        self.assertEqual(intent.id, "dict-1")


if __name__ == "__main__":
    unittest.main()
