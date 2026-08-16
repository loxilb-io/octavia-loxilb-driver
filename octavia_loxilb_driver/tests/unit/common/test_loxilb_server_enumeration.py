"""Bug #46: list_loxilb_server_lb_ids — enumerate bare lb_ids from LoxiLB VMs.

A per-LB LoxiLB VM is named ``loxilb-{lb_id}`` (bare Octavia UUID). The
heartbeat enumerates these to find every live LB regardless of Octavia create
order — the empty-LB-then-add-listener flow writes no loadbalancer-type mapping
row, so the mapping-store enumeration alone returned 0 LBs. The helper MUST:
  - return the bare lb_id for ``loxilb-{uuid}`` servers,
  - EXCLUDE the shared ``loxilb-base-{...}`` base-image VM,
  - EXCLUDE non-LB ``loxilb-*`` artefacts (e.g. ``loxilb-vip-*``),
  - degrade to an empty set on a Nova list failure.
"""

import unittest
from unittest.mock import MagicMock

from octavia_loxilb_driver.common import openstack_sdk_utils


def _server(name):
    s = MagicMock()
    s.name = name
    return s


class TestListLoxilbServerLbIds(unittest.TestCase):
    def _conn_with(self, names):
        conn = MagicMock()
        conn.compute.servers.return_value = [_server(n) for n in names]
        return conn

    def test_returns_bare_lb_id_for_per_lb_vm(self):
        lb_uuid = "2d84d4dc-1111-2222-3333-444455556666"
        conn = self._conn_with([f"loxilb-{lb_uuid}"])
        result = openstack_sdk_utils.list_loxilb_server_lb_ids(conn)
        self.assertEqual(result, {lb_uuid})

    def test_excludes_base_image_vm(self):
        conn = self._conn_with(["loxilb-base-abcd1234"])
        self.assertEqual(
            openstack_sdk_utils.list_loxilb_server_lb_ids(conn), set()
        )

    def test_excludes_vip_artefact(self):
        lb_uuid = "2d84d4dc-1111-2222-3333-444455556666"
        conn = self._conn_with([f"loxilb-vip-{lb_uuid}"])
        self.assertEqual(
            openstack_sdk_utils.list_loxilb_server_lb_ids(conn), set()
        )

    def test_mixed_population(self):
        a = "11111111-1111-1111-1111-111111111111"
        b = "22222222-2222-2222-2222-222222222222"
        conn = self._conn_with(
            [
                f"loxilb-{a}",
                "loxilb-base-deadbeef",
                f"loxilb-vip-{a}",
                f"loxilb-{b}",
                "some-other-vm",
            ]
        )
        self.assertEqual(
            openstack_sdk_utils.list_loxilb_server_lb_ids(conn), {a, b}
        )

    def test_nova_list_failure_returns_empty_set(self):
        conn = MagicMock()
        conn.compute.servers.side_effect = RuntimeError("nova down")
        self.assertEqual(
            openstack_sdk_utils.list_loxilb_server_lb_ids(conn), set()
        )


if __name__ == "__main__":
    unittest.main()
