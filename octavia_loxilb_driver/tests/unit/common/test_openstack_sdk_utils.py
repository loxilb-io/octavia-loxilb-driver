"""Unit tests for Phase 9 Plan 03 openstack_sdk_utils HA primitives.

Covers (09-03 Task 2):
  - create_server_group / delete_server_group anti-affinity helpers (D-08).
  - create_vm threading scheduler_hints and availability_zone (D-08/D-09),
    using the EXACT kwarg name confirmed live in 09-SPIKE.md (``scheduler_hints``
    on the compute-proxy create_server, openstacksdk 0.61.0 floor).
  - regression: the SINGLE create_vm path is unchanged when scheduler_hints /
    availability_zone are None (keys absent from server_args).
"""
import unittest
from unittest import mock

from octavia_loxilb_driver.common import openstack_sdk_utils


def _conn_for_create_vm():
    """A mock SDK conn whose image/flavor resolution succeeds."""
    conn = mock.MagicMock()
    image = mock.MagicMock()
    image.id = "img-1"
    flavor = mock.MagicMock()
    flavor.id = "flv-1"
    # resolve_image / find_flavor_by_name are patched per-test; the create_server
    # return is a plain server, and wait_for_server echoes it back.
    server = mock.MagicMock()
    server.id = "srv-1"
    conn.compute.create_server.return_value = server
    conn.compute.wait_for_server.return_value = server
    return conn, image, flavor


class TestServerGroupHelpers(unittest.TestCase):
    def test_create_server_group_default_soft_anti_affinity(self):
        conn = mock.MagicMock()
        sg = mock.MagicMock()
        sg.id = "sg-123"
        conn.compute.create_server_group.return_value = sg
        lb_id = "11111111-2222-3333-4444-555555555555"

        result = openstack_sdk_utils.create_server_group(conn, lb_id)

        # Default is soft-anti-affinity so a single-compute-host cloud
        # (DevStack/testbed) co-locates the pair instead of NoValidHost-ing the
        # second VM. WR-04: singular policy= form (microversion 2.64+ contract).
        conn.compute.create_server_group.assert_called_once_with(
            name=f"loxilb-as-{lb_id}", policy="soft-anti-affinity"
        )
        self.assertIs(result, sg)

    def test_create_server_group_custom_policy(self):
        conn = mock.MagicMock()
        openstack_sdk_utils.create_server_group(
            conn, "lb-x", policy="affinity"
        )
        _, kwargs = conn.compute.create_server_group.call_args
        # WR-04: singular policy= form, not the deprecated policies=[...] list.
        self.assertEqual(kwargs["policy"], "affinity")
        self.assertNotIn("policies", kwargs)

    def test_delete_server_group_ignore_missing(self):
        conn = mock.MagicMock()
        openstack_sdk_utils.delete_server_group(conn, "sg-123")
        conn.compute.delete_server_group.assert_called_once_with(
            "sg-123", ignore_missing=True
        )


class TestCreateVmSchedulerHints(unittest.TestCase):
    def _call(self, **extra):
        conn, image, flavor = _conn_for_create_vm()
        with mock.patch.object(
            openstack_sdk_utils, "resolve_image", return_value=image
        ), mock.patch.object(
            openstack_sdk_utils, "find_flavor_by_name", return_value=flavor
        ):
            openstack_sdk_utils.create_vm(
                conn,
                name="loxilb-x",
                image_tag="tag",
                flavor_name="flv",
                network_id="net-1",
                **extra,
            )
        _, kwargs = conn.compute.create_server.call_args
        return kwargs

    def test_scheduler_hints_threaded_with_spike_kwarg(self):
        kwargs = self._call(scheduler_hints={"group": "sg-1"})
        # 09-SPIKE.md A1: the confirmed kwarg name is 'scheduler_hints'.
        self.assertIn("scheduler_hints", kwargs)
        self.assertEqual(kwargs["scheduler_hints"], {"group": "sg-1"})

    def test_scheduler_hints_absent_when_none(self):
        kwargs = self._call()
        self.assertNotIn("scheduler_hints", kwargs)

    def test_availability_zone_threaded(self):
        kwargs = self._call(availability_zone="az1")
        self.assertEqual(kwargs["availability_zone"], "az1")

    def test_availability_zone_absent_when_none(self):
        kwargs = self._call()
        self.assertNotIn("availability_zone", kwargs)

    def test_single_path_unchanged(self):
        """Regression: no HA kwargs => server_args has no HA keys."""
        kwargs = self._call(user_data="#cloud-config\n")
        self.assertNotIn("scheduler_hints", kwargs)
        self.assertNotIn("availability_zone", kwargs)
        self.assertNotIn("metadata", kwargs)
        self.assertEqual(kwargs["name"], "loxilb-x")
        self.assertEqual(kwargs["user_data"], "#cloud-config\n")

    def test_metadata_threaded(self):
        """CR-03: metadata (e.g. the --self index) reaches create_server."""
        kwargs = self._call(metadata={"loxilb_self_idx": "1"})
        self.assertEqual(kwargs["metadata"], {"loxilb_self_idx": "1"})

    def test_metadata_absent_when_none(self):
        kwargs = self._call()
        self.assertNotIn("metadata", kwargs)


class TestGetServerSelfIdx(unittest.TestCase):
    """CR-03: map a Nova server back to its BFD --self index via metadata."""

    def _srv(self, metadata):
        srv = mock.MagicMock()
        srv.metadata = metadata
        return srv

    def test_reads_int_index(self):
        srv = self._srv(
            {openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: "1"}
        )
        self.assertEqual(openstack_sdk_utils.get_server_self_idx(srv), 1)

    def test_missing_metadata_returns_none(self):
        self.assertIsNone(openstack_sdk_utils.get_server_self_idx(self._srv({})))

    def test_non_int_returns_none(self):
        srv = self._srv(
            {openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: "notanint"}
        )
        self.assertIsNone(openstack_sdk_utils.get_server_self_idx(srv))


class TestResolveDeadPairIdx(unittest.TestCase):
    """B5: identify the dead A/S node --self idx from the DURABLE Nova-metadata
    stamp, NOT the cistate ``instance`` field.

    Native BFD reports the SAME cistate instance name ("llb-inst0") on both
    nodes, so the old ``int(instance)`` parse never resolved an index and
    auto-heal never fired. The pair VMs are stamped --self=0/1 in Nova metadata;
    when exactly one survives in Nova (the other was hard-deleted on failover),
    the dead idx is the stamp no longer present.
    """

    def _srv(self, idx):
        srv = mock.MagicMock()
        srv.metadata = (
            {openstack_sdk_utils.LOXILB_SELF_IDX_META_KEY: str(idx)}
            if idx is not None
            else {}
        )
        return srv

    def _resolve(self, servers, has_group=True):
        # Per-LB topology guard: a lone survivor is only a "dead pair" for an
        # actual ACTIVE_STANDBY LB, which has the driver-created anti-affinity
        # server group. has_group=True simulates an A/S LB (pair); has_group=False
        # a SINGLE-flavor LB (no group -> NOT a dead pair).
        sg = mock.MagicMock() if has_group else None
        with mock.patch.object(
            openstack_sdk_utils, "list_loxilb_servers_for_lb",
            return_value=servers,
        ), mock.patch.object(
            openstack_sdk_utils, "get_server_group_for_lb",
            return_value=sg,
        ):
            return openstack_sdk_utils.resolve_dead_pair_idx(
                mock.MagicMock(), "lb-1"
            )

    def test_survivor_idx0_means_dead_is_1(self):
        self.assertEqual(self._resolve([self._srv(0)]), 1)

    def test_survivor_idx1_means_dead_is_0(self):
        self.assertEqual(self._resolve([self._srv(1)]), 0)

    def test_single_flavor_lb_no_server_group_returns_none(self):
        # Coexistence / Pitfall 4: a SINGLE-flavor LB has exactly one node (idx 0)
        # but NO anti-affinity server group -> it is NOT a dead pair, so never
        # auto-heal it (otherwise failover_pair rebuilds a phantom node into a
        # nonexistent group -> scheduler_hints group=None -> Nova 400).
        self.assertIsNone(self._resolve([self._srv(0)], has_group=False))

    def test_server_group_lookup_failure_degrades_to_none(self):
        # Cannot positively confirm A/S -> degrade, NEVER guess.
        with mock.patch.object(
            openstack_sdk_utils, "list_loxilb_servers_for_lb",
            return_value=[self._srv(0)],
        ), mock.patch.object(
            openstack_sdk_utils, "get_server_group_for_lb",
            side_effect=RuntimeError("nova down"),
        ):
            self.assertIsNone(
                openstack_sdk_utils.resolve_dead_pair_idx(
                    mock.MagicMock(), "lb-1"
                )
            )

    def test_healthy_pair_both_present_returns_none(self):
        self.assertIsNone(self._resolve([self._srv(0), self._srv(1)]))

    def test_zero_live_returns_none(self):
        self.assertIsNone(self._resolve([]))

    def test_untagged_survivor_returns_none(self):
        # CR-03/WR-09: never guess a node we cannot positively identify.
        self.assertIsNone(self._resolve([self._srv(None)]))

    def test_both_survivors_same_idx_is_ambiguous_none(self):
        self.assertIsNone(self._resolve([self._srv(0), self._srv(0)]))

    def test_sdk_failure_degrades_to_none(self):
        with mock.patch.object(
            openstack_sdk_utils, "list_loxilb_servers_for_lb",
            side_effect=RuntimeError("nova down"),
        ):
            self.assertIsNone(
                openstack_sdk_utils.resolve_dead_pair_idx(
                    mock.MagicMock(), "lb-1"
                )
            )


if __name__ == "__main__":
    unittest.main()


class TestConnectionCaching(unittest.TestCase):
    """Connection-leak fix: get_openstack_connection() reuses a per-thread conn.

    Previously every call built a fresh, never-closed openstack.connect() — the
    HeartbeatService alone made several per LB per 30s cycle and exhausted MySQL
    max_connections live. The factory now caches one Connection per thread.
    """

    def setUp(self):
        # Reset the module thread-local so each test starts cold.
        openstack_sdk_utils._tls = type(openstack_sdk_utils._tls)()

    def tearDown(self):
        openstack_sdk_utils._tls = type(openstack_sdk_utils._tls)()

    def test_same_thread_reuses_one_connection(self):
        sentinel = mock.MagicMock(name="conn")
        with mock.patch.object(
            openstack_sdk_utils, "_build_openstack_connection",
            return_value=sentinel,
        ) as build:
            c1 = openstack_sdk_utils.get_openstack_connection()
            c2 = openstack_sdk_utils.get_openstack_connection()
            c3 = openstack_sdk_utils.get_sdk_connection()  # alias shares the cache
        self.assertIs(c1, sentinel)
        self.assertIs(c2, sentinel)
        self.assertIs(c3, sentinel)
        build.assert_called_once()  # built ONCE, not per call

    def test_distinct_threads_get_distinct_connections(self):
        import threading as _t

        results = {}
        # Each _build call returns a NEW object so we can prove no cross-thread
        # sharing (each thread caches its own).
        with mock.patch.object(
            openstack_sdk_utils, "_build_openstack_connection",
            side_effect=lambda: mock.MagicMock(),
        ):
            def worker(key):
                a = openstack_sdk_utils.get_openstack_connection()
                b = openstack_sdk_utils.get_openstack_connection()
                results[key] = (a, b)

            t1 = _t.Thread(target=worker, args=("t1",))
            t2 = _t.Thread(target=worker, args=("t2",))
            t1.start()
            t2.start()
            t1.join()
            t2.join()
        # within a thread: identical; across threads: distinct
        self.assertIs(results["t1"][0], results["t1"][1])
        self.assertIs(results["t2"][0], results["t2"][1])
        self.assertIsNot(results["t1"][0], results["t2"][0])
