"""D-06 admin_state in-place toggle tests (Plan 08-03 Task 2).

Toggling ``admin_state_up`` on a LIVE serving LB must reprogram ONLY the LoxiLB
child rule and preserve the Octavia LB row + VIP — never a full teardown/recreate
(``self.create``/``self.delete``), and never a VIP deallocation (bug #48 / Pitfall
5). v6.0 has no PATCH verb (08-SWAGGER-DECISION.md = path 2), so the mechanism is:

  - disable (admin_state_up=False): ``api_client.delete_loadbalancer_rule`` removes
    only the child rule; LB row + VIP persist; operating_status -> OFFLINE.
  - enable  (admin_state_up=True):  re-POST the composite via
    ``lb_to_loxilb_service_from_dict`` + ``api_client.create_loadbalancer``
    (idempotent upsert keyed VIP:port:proto); operating_status -> ONLINE.

A delete-rule failure on disable must NOT propagate as a VIP-orphaning hard
failure (Pitfall 5). Non-admin_state updates are unaffected (regression lock).
"""
import unittest
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from octavia_loxilb_driver.db.models import Base
from octavia_loxilb_driver.db.store import ResourceMappingStore
from octavia_loxilb_driver.driver import loadbalancer_driver


class TestAdminStateInPlaceToggle(unittest.TestCase):
    def setUp(self):
        self.config = mock.MagicMock()
        # Keep the dict-native translator happy with concrete resolved values.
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
            "loadbalancer_id": "lb-as",
            "id": "lb-as",
            "project_id": "proj-1",
            "vip_address": "192.168.1.50",
            "listeners": [
                {"id": "lsnr-a", "protocol": "HTTP", "protocol_port": 80},
            ],
        }
        self.service_key = "192.168.1.50:80/tcp"
        # Pre-seed the per-listener composite mapping (the post-CR-03 shape).
        self.store.insert_resource_mapping(
            octavia_id="lb-as:lsnr-a",
            project_id="proj-1",
            octavia_resource_type="loadbalancer",
            service_name=self.service_key,
            vip="192.168.1.50",
            port=80,
            loxilb_collapsed_protocol="tcp",
        )

    def tearDown(self):
        self.engine.dispose()

    def test_disable_deletes_only_the_child_rule(self):
        """disable -> delete_loadbalancer_rule, OFFLINE, no teardown/VIP dealloc."""
        with mock.patch.object(
            self.driver, "delete"
        ) as mock_delete, mock.patch.object(
            self.driver, "create"
        ) as mock_create:
            result = self.driver.update(self.lb, {"admin_state_up": False})

        # Child rule removed (parsed from the mapped service key).
        self.api_client.delete_loadbalancer_rule.assert_called_once()
        call = self.api_client.delete_loadbalancer_rule.call_args
        # ip, port, protocol from "192.168.1.50:80/tcp"
        self.assertEqual(call.args[0], "192.168.1.50")
        self.assertEqual(call.args[1], 80)
        self.assertEqual(call.args[2], "tcp")

        # NO full teardown/recreate, NO VIP-deallocating full delete.
        mock_delete.assert_not_called()
        mock_create.assert_not_called()
        self.api_client.delete_loadbalancer.assert_not_called()

        # The Octavia LB mapping row (proxy for the row+VIP) is preserved.
        self.assertEqual(
            self.store.get_by_octavia_id("lb-as:lsnr-a"), self.service_key
        )

        # operating_status reported OFFLINE.
        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("operating_status"), "OFFLINE")

    def test_enable_reposts_composite_upsert(self):
        """enable -> create_loadbalancer (idempotent upsert), ONLINE, no teardown."""
        with mock.patch.object(
            self.driver, "delete"
        ) as mock_delete, mock.patch.object(
            self.driver, "create"
        ) as mock_create:
            result = self.driver.update(self.lb, {"admin_state_up": True})

        # Re-POST the composite (idempotent upsert), not a full create()/delete().
        self.api_client.create_loadbalancer.assert_called_once()
        mock_delete.assert_not_called()
        mock_create.assert_not_called()
        self.api_client.delete_loadbalancer.assert_not_called()

        self.assertIsInstance(result, dict)
        self.assertEqual(result.get("operating_status"), "ONLINE")

    def test_disable_never_deallocates_vip_even_if_rule_delete_fails(self):
        """Pitfall 5: a delete-rule error must not orphan the octavia VIP."""
        self.api_client.delete_loadbalancer_rule.side_effect = RuntimeError(
            "loxilb down"
        )
        with mock.patch.object(
            self.driver, "delete"
        ) as mock_delete, mock.patch.object(self.driver, "create"):
            # Must NOT propagate as a hard failure that orphans the VIP.
            result = self.driver.update(self.lb, {"admin_state_up": False})

        mock_delete.assert_not_called()
        self.api_client.delete_loadbalancer.assert_not_called()
        # Mapping row (VIP) preserved despite the rule-delete failure.
        self.assertEqual(
            self.store.get_by_octavia_id("lb-as:lsnr-a"), self.service_key
        )
        self.assertEqual(result.get("operating_status"), "OFFLINE")

    def test_non_admin_state_update_unaffected(self):
        """Regression lock: a name-only update still takes the modify path."""
        self.api_client.get_loadbalancer.return_value = {
            "serviceArguments": {
                "externalIP": "192.168.1.50",
                "port": 80,
                "protocol": "tcp",
            },
            "endpoints": [],
        }
        self.api_client.update_loadbalancer.return_value = {"status": "success"}

        self.driver.update(self.lb, {"name": "renamed"})

        # The modify path runs update_loadbalancer; the admin_state primitives
        # are untouched.
        self.api_client.update_loadbalancer.assert_called_once()
        self.api_client.delete_loadbalancer_rule.assert_not_called()


if __name__ == "__main__":
    unittest.main()
