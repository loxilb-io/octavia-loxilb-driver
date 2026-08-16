"""HeartbeatService unit tests — Phase 4 plan 05 Task 1.

Covers RUNTIME-09 (heartbeat loop), D-11 (operating_status only),
D-10 (cotyledon.Service subclass), and Pitfall 2 (no provisioning_status
set in heartbeat path).
"""

import unittest
from unittest.mock import MagicMock, patch

from oslo_config import cfg

CONF = cfg.CONF


class TestHeartbeatService(unittest.TestCase):
    """Unit tests for HeartbeatService (RUNTIME-09 / D-10 / D-11)."""

    def setUp(self):
        """Set up mocks used across tests."""
        # Lazy import after oslo.config is available in the test process.
        from octavia_loxilb_driver.common import heartbeat_service
        self.heartbeat_service = heartbeat_service

        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30

        self.mock_strategy = MagicMock()
        # #46: default the strategy live-VM enumeration to empty so these
        # (pre-#46) tests exercise the store-based enumeration deterministically.
        self.mock_strategy.list_live_lb_ids.return_value = set()
        self.mock_store = MagicMock()

    def _make_service(self):
        """Instantiate HeartbeatService with worker_id=0."""
        with patch.object(
            self.heartbeat_service.cotyledon.Service,
            "__init__",
            return_value=None,
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        # CR-05 fix: _stop_event is initialised inside __init__ after
        # super().__init__() which is patched to return None — ensure the
        # attribute exists so tests that call run() or terminate() work.
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    def test_run_one_cycle_calls_heartbeat(self):
        """RUNTIME-09: _run_one_cycle enumerates store.list_all_lb_mappings()
        and calls strategy.heartbeat() for each LB row."""
        svc = self._make_service()

        row1 = MagicMock()
        row1.octavia_id = "lb-uuid-1"
        self.mock_store.list_all_lb_mappings.return_value = [row1]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        self.mock_store.list_all_lb_mappings.assert_called_once()
        self.mock_strategy.heartbeat.assert_called_once()
        # Verify heartbeat received a SimpleNamespace with the correct id.
        call_arg = self.mock_strategy.heartbeat.call_args[0][0]
        self.assertEqual(call_arg.id, "lb-uuid-1")

    def test_push_operating_status_only(self):
        """D-11: push_lb_status is called with operating_status=ONLINE but
        provisioning_status=None — never a real provisioning_status value."""
        svc = self._make_service()

        row1 = MagicMock()
        row1.octavia_id = "lb-uuid-2"
        self.mock_store.list_all_lb_mappings.return_value = [row1]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()
            mock_pusher.push_lb_status.assert_called_once_with(
                "lb-uuid-2",
                provisioning_status=None,
                operating_status="ONLINE",
            )

    def test_admin_down_lb_pushes_offline_over_liveness(self):
        """#48: an admin_state_up=False LB must report OFFLINE even when the
        liveness probe (strategy.heartbeat) returns ONLINE.

        Without this guard the HeartbeatService overwrote the create-flow's
        OFFLINE push back to ONLINE every cycle, so a disabled-created LB never
        stayed OFFLINE (failing octavia-tempest LoadBalancerScenarioTest line
        180, asserts OPERATING_STATUS==OFFLINE while admin-down).
        """
        svc = self._make_service()

        row1 = MagicMock()
        row1.octavia_id = "lb-disabled-1"
        self.mock_store.list_all_lb_mappings.return_value = [row1]
        self.mock_strategy.heartbeat.return_value = "ONLINE"  # VM is live

        with patch.object(
            svc, "_lb_admin_state_up", return_value=False
        ), patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        mock_pusher.push_lb_status.assert_called_once_with(
            "lb-disabled-1",
            provisioning_status=None,
            operating_status="OFFLINE",
        )

    def test_admin_up_lb_keeps_liveness_status(self):
        """#48 regression: an enabled LB still reports its liveness result."""
        svc = self._make_service()

        row1 = MagicMock()
        row1.octavia_id = "lb-enabled-1"
        self.mock_store.list_all_lb_mappings.return_value = [row1]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch.object(
            svc, "_lb_admin_state_up", return_value=True
        ), patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        mock_pusher.push_lb_status.assert_called_once_with(
            "lb-enabled-1",
            provisioning_status=None,
            operating_status="ONLINE",
        )

    def test_heartbeat_interval_default(self):
        """RUNTIME-09 / T-04-05-02: heartbeat_interval default is 30 (< 60)."""
        # Read directly from the registered oslo.config option.
        from octavia_loxilb_driver.common import config as loxilb_config
        loxilb_config.register_opts(CONF)
        # The default must be < 60 so octavia-health-manager never flips LBs.
        CONF._opts.get("heartbeat_interval", {})
        # Access via the loxilb group.
        opt = None
        for o in loxilb_config.loxilb_opts:
            if o.name == "heartbeat_interval":
                opt = o
                break
        self.assertIsNotNone(opt, "heartbeat_interval opt not registered")
        self.assertEqual(opt.default, 30)
        self.assertLess(opt.default, 60)
        # oslo.config IntOpt stores min/max on the type object.
        self.assertLessEqual(opt.type.max, 59)

    def test_pitfall2_no_provisioning_active(self):
        """Pitfall 2 guard: push_lb_status MUST NOT be called with
        provisioning_status='ACTIVE' or any non-None provisioning_status
        from the heartbeat path."""
        svc = self._make_service()

        row1 = MagicMock()
        row1.octavia_id = "lb-uuid-3"
        self.mock_store.list_all_lb_mappings.return_value = [row1]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()
            call_kwargs = mock_pusher.push_lb_status.call_args[1]
            self.assertIsNone(
                call_kwargs.get("provisioning_status"),
                "Heartbeat must pass provisioning_status=None (D-11)",
            )
            # Ensure 'ACTIVE' or 'ERROR' never appear as positional arg.
            call_args = mock_pusher.push_lb_status.call_args[0]
            for arg in call_args:
                self.assertNotIn(arg, ("ACTIVE", "ERROR", "DELETED"))

    def test_probe_failure_pushes_offline(self):
        """Test 5: probe failure (strategy.heartbeat raises Exception) →
        push_lb_status called with operating_status=OFFLINE for that LB;
        other LBs still probed (loop continues)."""
        svc = self._make_service()

        row_fail = MagicMock()
        row_fail.octavia_id = "lb-fail"
        row_ok = MagicMock()
        row_ok.octavia_id = "lb-ok"
        self.mock_store.list_all_lb_mappings.return_value = [row_fail, row_ok]

        def _heartbeat_side_effect(intent):
            if intent.id == "lb-fail":
                raise RuntimeError("connection refused")
            return "ONLINE"

        self.mock_strategy.heartbeat.side_effect = _heartbeat_side_effect

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        calls = mock_pusher.push_lb_status.call_args_list
        self.assertEqual(len(calls), 2, "Both LBs must be pushed to")

        # Find the failing LB push.
        offline_call = next(
            (c for c in calls if c[0][0] == "lb-fail"), None
        )
        self.assertIsNotNone(offline_call)
        self.assertEqual(offline_call[1]["operating_status"], "OFFLINE")
        self.assertIsNone(offline_call[1]["provisioning_status"])

        # Find the healthy LB push.
        online_call = next(
            (c for c in calls if c[0][0] == "lb-ok"), None
        )
        self.assertIsNotNone(online_call)
        self.assertEqual(online_call[1]["operating_status"], "ONLINE")

    def test_empty_mappings_no_push(self):
        """Test 6: empty list_all_lb_mappings() → no push_lb_status calls."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = []

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()
            mock_pusher.push_lb_status.assert_not_called()

    def test_multiple_lbs_loop(self):
        """Test 7 (Pitfall 6): two LBs in list → two push calls."""
        svc = self._make_service()

        row_a = MagicMock()
        row_a.octavia_id = "lb-aaa"
        row_b = MagicMock()
        row_b.octavia_id = "lb-bbb"
        self.mock_store.list_all_lb_mappings.return_value = [row_a, row_b]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.assertEqual(
            mock_pusher.push_lb_status.call_count,
            2,
            "Two LBs must produce two push calls",
        )
        pushed_ids = {
            c[0][0] for c in mock_pusher.push_lb_status.call_args_list
        }
        self.assertSetEqual(pushed_ids, {"lb-aaa", "lb-bbb"})

    def test_terminate_sets_stop_event(self):
        """CR-05: terminate() sets _stop_event so run() exits without waiting
        for time.sleep() to expire (up to 59 s previously)."""
        svc = self._make_service()
        self.assertFalse(
            svc._stop_event.is_set(),
            "_stop_event must NOT be set before terminate()",
        )
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "terminate", return_value=None
        ):
            svc.terminate()
        self.assertTrue(
            svc._stop_event.is_set(),
            "terminate() must set _stop_event to wake run() immediately (CR-05)",
        )

    def test_run_exits_when_stop_event_set(self):
        """CR-05: run() exits its loop immediately when _stop_event is already set,
        rather than looping forever via 'while True'."""
        svc = self._make_service()
        # Pre-set the stop event to simulate terminate() having been called
        # before run() gets its first iteration — run() must exit without
        # calling _run_one_cycle at all.
        svc._stop_event.set()
        # Replace _run_one_cycle with a sentinel that raises if called.
        svc._run_one_cycle = MagicMock(side_effect=AssertionError("should not run"))

        # run() must return immediately without calling _run_one_cycle.
        svc.run()
        svc._run_one_cycle.assert_not_called()


class TestHeartbeatSkipDeletingLB(unittest.TestCase):
    """live-RCA 2026-06-25: the heartbeat MUST skip an LB that is being deleted.

    The amphora_style failover dim hard-kills the MASTER; the very next cycle's
    auto-heal (``_push_role_status_for_lb`` -> ``failover_pair``) "heals" the
    dead node by booting a fresh ``loxilb-{lb_id}`` VM faster than the in-flight
    cascade-delete reaps it, and re-pins the VIP — so the LB wedges in
    PENDING_DELETE forever with leaked ACTIVE VMs. ``_lb_is_deleting`` gates the
    whole probe; defensive default is False (proceed) on any DB error.
    """

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        self.heartbeat_service = heartbeat_service
        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        self.mock_strategy = MagicMock()
        self.mock_strategy.list_live_lb_ids.return_value = set()
        self.mock_store = MagicMock()

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service,
            "__init__",
            return_value=None,
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    @staticmethod
    def _inject_octavia_db(lb_obj, raise_on_get=False):
        """patch.dict context injecting fake ``octavia.db`` modules so
        ``_lb_is_deleting``'s in-function import resolves to a mock repo whose
        ``LoadBalancerRepository().get()`` returns ``lb_obj`` (or raises)."""
        import sys
        api_mod = MagicMock()
        repo_mod = MagicMock()
        lb_repo = MagicMock()
        if raise_on_get:
            lb_repo.get.side_effect = RuntimeError("db down")
        else:
            lb_repo.get.return_value = lb_obj
        repo_mod.LoadBalancerRepository.return_value = lb_repo
        api_mod.get_session.return_value.__enter__.return_value = MagicMock()
        api_mod.get_session.return_value.__exit__.return_value = False
        # `from octavia.db import api as db_apis` reads `api`/`repositories` as
        # ATTRIBUTES of the octavia.db module object — so wire them on the package
        # mock, not just as sys.modules submodule entries (a bare MagicMock would
        # hand back fresh child mocks and ignore the submodule entries).
        db_pkg = MagicMock()
        db_pkg.api = api_mod
        db_pkg.repositories = repo_mod
        return patch.dict(
            sys.modules,
            {
                "octavia": MagicMock(),
                "octavia.db": db_pkg,
                "octavia.db.api": api_mod,
                "octavia.db.repositories": repo_mod,
            },
        )

    # --- cycle-level wiring: a deleting LB is skipped ENTIRELY ----------------

    def test_pending_delete_lb_is_skipped_entirely(self):
        """No liveness probe, no status push for a PENDING_DELETE LB."""
        svc = self._make_service()
        row = MagicMock()
        row.octavia_id = "lb-deleting"
        self.mock_store.list_all_lb_mappings.return_value = [row]

        with patch.object(svc, "_lb_is_deleting", return_value=True), patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.mock_strategy.heartbeat.assert_not_called()
        mock_pusher.push_lb_status.assert_not_called()

    def test_live_lb_is_not_skipped(self):
        """A live LB (not deleting) still gets its normal heartbeat push."""
        svc = self._make_service()
        row = MagicMock()
        row.octavia_id = "lb-live"
        self.mock_store.list_all_lb_mappings.return_value = [row]
        self.mock_strategy.heartbeat.return_value = "ONLINE"

        with patch.object(svc, "_lb_is_deleting", return_value=False), patch.object(
            svc, "_lb_admin_state_up", return_value=True
        ), patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.mock_strategy.heartbeat.assert_called_once()
        mock_pusher.push_lb_status.assert_called_once_with(
            "lb-live", provisioning_status=None, operating_status="ONLINE"
        )

    # --- _lb_is_deleting logic ------------------------------------------------

    def test_is_deleting_true_for_pending_delete(self):
        svc = self._make_service()
        lb = MagicMock()
        lb.provisioning_status = "PENDING_DELETE"
        with self._inject_octavia_db(lb):
            self.assertTrue(svc._lb_is_deleting("lb-x"))

    def test_is_deleting_true_for_deleted(self):
        svc = self._make_service()
        lb = MagicMock()
        lb.provisioning_status = "DELETED"
        with self._inject_octavia_db(lb):
            self.assertTrue(svc._lb_is_deleting("lb-x"))

    def test_is_deleting_true_for_absent_row(self):
        """No DB row (phantom from a lingering VM name) -> skip."""
        svc = self._make_service()
        with self._inject_octavia_db(None):
            self.assertTrue(svc._lb_is_deleting("lb-gone"))

    def test_is_deleting_false_for_active(self):
        svc = self._make_service()
        lb = MagicMock()
        lb.provisioning_status = "ACTIVE"
        with self._inject_octavia_db(lb):
            self.assertFalse(svc._lb_is_deleting("lb-x"))

    def test_is_deleting_false_on_db_error(self):
        """Defensive: a transient DB error must NOT suppress a live LB."""
        svc = self._make_service()
        with self._inject_octavia_db(None, raise_on_get=True):
            self.assertFalse(svc._lb_is_deleting("lb-x"))


class TestMemberStatusMapping(unittest.TestCase):
    """#42: pure mapping from LoxiLB endpoint state -> member operating_status."""

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        self.hb = heartbeat_service

    def test_ok_maps_online(self):
        self.assertEqual(
            self.hb.map_endpoint_state_to_member_status("ok", enabled=True),
            "ONLINE",
        )

    def test_nok_maps_error(self):
        self.assertEqual(
            self.hb.map_endpoint_state_to_member_status("nok", enabled=True),
            "ERROR",
        )

    def test_red_maps_error(self):
        self.assertEqual(
            self.hb.map_endpoint_state_to_member_status("red", enabled=True),
            "ERROR",
        )

    def test_disabled_member_maps_offline_regardless_of_state(self):
        """An admin-disabled member is OFFLINE even if its probe says ok."""
        self.assertEqual(
            self.hb.map_endpoint_state_to_member_status("ok", enabled=False),
            "OFFLINE",
        )

    def test_unknown_state_maps_none(self):
        """An unknown/missing endpoint state yields None (no status pushed)."""
        self.assertIsNone(
            self.hb.map_endpoint_state_to_member_status(None, enabled=True)
        )


class TestHeartbeatMemberFeedback(unittest.TestCase):
    """#42: HeartbeatService pushes per-member operating_status from loxilb health."""

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        self.heartbeat_service = heartbeat_service
        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        self.mock_strategy = MagicMock()
        # #46: default strategy live-VM enumeration to empty so the #42 tests
        # exercise the store-based enumeration deterministically.
        self.mock_strategy.list_live_lb_ids.return_value = set()
        self.mock_store = MagicMock()

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "__init__", return_value=None
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    def _member_row(self, member_id, ip, enabled=True, has_hm=True):
        row = MagicMock()
        row.member_id = member_id
        row.endpoint_ip = ip
        row.enabled = enabled
        # #51: has_health_monitor gates whether the heartbeat translates
        # endpoint state into ONLINE/ERROR. Existing #42 tests default to True
        # so they keep exercising the ONLINE/ERROR path unchanged.
        row.has_health_monitor = has_hm
        return row

    def test_no_hm_member_not_pushed_keeps_no_monitor(self):
        """#51 (RED): a member whose pool has NO health monitor
        (has_health_monitor=False) must NOT be pushed ONLINE from a loxilb
        endpoint currState='ok' — the create-flow set it NO_MONITOR and the
        ~30s heartbeat tick must not overwrite it. Pre-#51 the heartbeat mapped
        'ok'->ONLINE unconditionally (the race that failed RUN6
        MemberAPITest1.test_ipv4_HTTP_RR_member_create)."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m-nohm", "10.2.1.91", has_hm=False),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {"10.2.1.91": "ok"}

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        # The no-HM member must NOT appear in any member batch push (it is
        # left untouched at its create-flow NO_MONITOR).
        if mock_pusher.push_status_batch.called:
            payload = mock_pusher.push_status_batch.call_args[0][0]
            ids = {m["id"] for m in payload.get("members", [])}
            self.assertNotIn(
                "m-nohm",
                ids,
                "no-HM member must not be pushed ONLINE/ERROR by the heartbeat",
            )

    def test_with_hm_member_still_maps_ok_online_nok_error(self):
        """#51 regression guard for #42: members WHOSE pool HAS an HM
        (has_health_monitor=True) still get 'ok'->ONLINE and 'nok'->ERROR.
        Proves #51 is a targeted suppression of unmonitored members, NOT a
        blanket disable of member health feedback."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m-ok", "10.2.1.91", has_hm=True),
            self._member_row("m-bad", "10.2.2.242", has_hm=True),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {
            "10.2.1.91": "ok",
            "10.2.2.242": "nok",
        }

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.assertTrue(mock_pusher.push_status_batch.called)
        payload = mock_pusher.push_status_batch.call_args[0][0]
        members = {m["id"]: m["operating_status"] for m in payload["members"]}
        self.assertEqual(members["m-ok"], "ONLINE")
        self.assertEqual(members["m-bad"], "ERROR")

    def test_missing_hm_flag_defaults_to_monitored(self):
        """#51 back-compat: a member-mapping row written BEFORE the
        has_health_monitor column existed (value None/absent) is treated as
        monitored (has-HM) so an already-monitored member is NOT silently
        suppressed. Default for old rows = True."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        old_row = self._member_row("m-old", "10.2.1.91")
        old_row.has_health_monitor = None  # pre-migration row
        self.mock_store.list_all_member_mappings.return_value = [old_row]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {"10.2.1.91": "ok"}

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.assertTrue(mock_pusher.push_status_batch.called)
        payload = mock_pusher.push_status_batch.call_args[0][0]
        members = {m["id"]: m["operating_status"] for m in payload["members"]}
        self.assertEqual(members["m-old"], "ONLINE")

    def test_cycle_pushes_member_status_from_endpoint_health(self):
        """member1 ep ok -> ONLINE; member2 ep nok -> ERROR (batch push)."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m1", "10.2.1.91"),
            self._member_row("m2", "10.2.2.242"),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        # strategy.member_health(intent) -> {endpoint_ip: currState}
        self.mock_strategy.member_health.return_value = {
            "10.2.1.91": "ok",
            "10.2.2.242": "nok",
        }

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.assertTrue(mock_pusher.push_status_batch.called)
        payload = mock_pusher.push_status_batch.call_args[0][0]
        members = {m["id"]: m["operating_status"] for m in payload["members"]}
        self.assertEqual(members["m1"], "ONLINE")
        self.assertEqual(members["m2"], "ERROR")

    def test_member_status_push_omits_provisioning_status(self):
        """#42/D-11: member feedback must NOT set provisioning_status."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m1", "10.2.1.91"),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {"10.2.1.91": "ok"}

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        payload = mock_pusher.push_status_batch.call_args[0][0]
        for m in payload["members"]:
            self.assertNotIn("provisioning_status", m)

    def test_disabled_member_pushed_offline(self):
        """An admin-disabled member -> OFFLINE regardless of probe state."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m3", "10.2.3.3", enabled=False),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {"10.2.3.3": "ok"}

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        payload = mock_pusher.push_status_batch.call_args[0][0]
        members = {m["id"]: m["operating_status"] for m in payload["members"]}
        self.assertEqual(members["m3"], "OFFLINE")

    def test_member_health_failure_does_not_break_lb_heartbeat(self):
        """member_health raising must not stop the LB-level heartbeat push."""
        svc = self._make_service()
        lb_row = MagicMock()
        lb_row.octavia_id = "lb-1"
        self.mock_store.list_all_lb_mappings.return_value = [lb_row]
        self.mock_strategy.list_live_lb_ids.return_value = set()
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m1", "10.2.1.91"),
        ]
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.side_effect = RuntimeError("boom")

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        # LB heartbeat still pushed despite member_health failure.
        mock_pusher.push_lb_status.assert_called_once()


class TestHeartbeatEnumeration(unittest.TestCase):
    """#46: HeartbeatService must enumerate EVERY live LB regardless of the
    Octavia create order — including the empty-LB-then-add-listener flow where
    NO ``octavia_resource_type=='loadbalancer'`` mapping row is ever written.

    Before #46 the cycle enumerated only ``store.list_all_lb_mappings()`` (the
    loadbalancer-type rows), so a real live LB whose mapping rows are only
    listener/pool/member produced 0 probed LBs and per-member status never
    converged.
    """

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        self.heartbeat_service = heartbeat_service
        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        self.mock_strategy = MagicMock()
        self.mock_store = MagicMock()

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "__init__", return_value=None
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    def _member_row(self, member_id, ip, enabled=True):
        row = MagicMock()
        row.member_id = member_id
        row.endpoint_ip = ip
        row.enabled = enabled
        return row

    def test_enumerates_lb_when_only_strategy_knows_it(self):
        """RED (#46): no loadbalancer-type mapping row exists (empty-LB flow),
        but the strategy's live-VM enumeration knows the LB. The heartbeat MUST
        probe it (pre-fix enumerated 0)."""
        svc = self._make_service()
        # The Bug #46 reality: 0 loadbalancer-type rows.
        self.mock_store.list_all_lb_mappings.return_value = []
        # But the LB IS live — strategy enumerates its loxilb-{lb_id} VM.
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-live-1"}
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_store.list_all_member_mappings.return_value = []
        self.mock_strategy.member_health.return_value = {}

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        self.mock_strategy.heartbeat.assert_called_once()
        intent = self.mock_strategy.heartbeat.call_args[0][0]
        self.assertEqual(
            intent.id,
            "lb-live-1",
            "Heartbeat must receive the real bare lb_id from strategy enumeration",
        )

    def test_push_member_status_invoked_per_enumerated_lb(self):
        """#46: _push_member_status_for_lb runs for every strategy-enumerated LB
        even with zero loadbalancer-type mapping rows."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = []
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-a", "lb-b"}
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        self.mock_store.list_all_member_mappings.return_value = []

        captured = []
        orig = svc._push_member_status_for_lb

        def _spy(intent):
            captured.append(intent.id)
            return orig(intent)

        svc._push_member_status_for_lb = _spy

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        self.assertEqual(set(captured), {"lb-a", "lb-b"})

    def test_member_converges_online_via_strategy_enumeration(self):
        """#46 end-to-end shape: strategy enumerates the LB, member_health
        reports ok, and the member is pushed ONLINE — the path that was dead
        when enumeration returned 0."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = []
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-live-1"}
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_store.list_all_member_mappings.return_value = [
            self._member_row("m1", "10.2.1.91"),
            self._member_row("m2", "10.2.2.242"),
        ]
        self.mock_strategy.member_health.return_value = {
            "10.2.1.91": "ok",
            "10.2.2.242": "nok",
        }

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        self.assertTrue(mock_pusher.push_status_batch.called)
        payload = mock_pusher.push_status_batch.call_args[0][0]
        members = {m["id"]: m["operating_status"] for m in payload["members"]}
        self.assertEqual(members["m1"], "ONLINE")
        self.assertEqual(members["m2"], "ERROR")

    def test_composite_lb_row_octavia_id_resolved_to_bare_lb_id(self):
        """#46 constraint: when only a composite loadbalancer-type row exists
        ('{lb_id}:{listener_id}'), the heartbeat must receive the BARE lb_id
        (the VM is named loxilb-{lb_id}), not the composite key."""
        svc = self._make_service()
        composite_row = MagicMock()
        composite_row.octavia_id = "lb-uuid-9:listener-uuid-3"
        self.mock_store.list_all_lb_mappings.return_value = [composite_row]
        # Strategy enumeration empty so only the store source contributes.
        self.mock_strategy.list_live_lb_ids.return_value = set()
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        self.mock_store.list_all_member_mappings.return_value = []

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        intent = self.mock_strategy.heartbeat.call_args[0][0]
        self.assertEqual(intent.id, "lb-uuid-9")

    def test_union_dedupes_strategy_and_store_sources(self):
        """#46: the same LB known to BOTH sources is probed once (set union)."""
        svc = self._make_service()
        row = MagicMock()
        row.octavia_id = "lb-dup"  # bare in store
        self.mock_store.list_all_lb_mappings.return_value = [row]
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-dup"}
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        self.mock_store.list_all_member_mappings.return_value = []

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        self.assertEqual(self.mock_strategy.heartbeat.call_count, 1)

    def test_strategy_enumeration_failure_falls_back_to_store(self):
        """#46 isolation: list_live_lb_ids raising must not suppress the store
        enumeration (and vice versa)."""
        svc = self._make_service()
        row = MagicMock()
        row.octavia_id = "lb-store-only"
        self.mock_store.list_all_lb_mappings.return_value = [row]
        self.mock_strategy.list_live_lb_ids.side_effect = RuntimeError("nova down")
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        self.mock_store.list_all_member_mappings.return_value = []

        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ):
            svc._run_one_cycle()

        intent = self.mock_strategy.heartbeat.call_args[0][0]
        self.assertEqual(intent.id, "lb-store-only")


class TestHeartbeatRoleHookActiveStandby(unittest.TestCase):
    """07-04 (HA-02/HA-03): the external ACTIVE_STANDBY cistate role hook.

    Strand B wiring — when ``deployment_topology == 'external'`` AND
    ``default_topology == 'ACTIVE_STANDBY'`` the HeartbeatService consults the
    07-03 ``ha/cistate_poller`` (per-node poll + role->operating_status) and
    pushes the cluster-role-derived operating_status for each LB through the SAME
    single status_pusher point with ``provisioning_status=None`` (D-11).

    These tests mock ``ha.cistate_poller`` + ``status_pusher`` so the heavy
    octavia/taskflow stack is never imported — a real pass/fail signal locally.
    """

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service

        # Import the poller submodule so 'octavia_loxilb_driver.ha.cistate_poller'
        # is a resolvable attribute on the 'ha' package for patch() below
        # (mock.patch does not auto-import an unloaded submodule).
        from octavia_loxilb_driver.ha import cistate_poller  # noqa: F401
        self.heartbeat_service = heartbeat_service

        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        # Default: gate ON (external + ACTIVE_STANDBY). Individual tests flip it.
        self.mock_conf.loxilb.deployment_topology = "external"
        self.mock_conf.loxilb.default_topology = "ACTIVE_STANDBY"

        self.mock_strategy = MagicMock()
        # ExternalClusterStrategy exposes .api_client + .config — the role hook
        # resolves the LoxiLBAPIClient from the strategy the service holds.
        self.mock_strategy.api_client = MagicMock(name="api_client")
        self.mock_strategy.config = self.mock_conf.loxilb
        # Keep base-heartbeat behavior deterministic.
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        # Source 1 enumeration empty so the store rows drive enumeration + vip.
        self.mock_strategy.list_live_lb_ids.return_value = set()

        self.mock_store = MagicMock()
        self.mock_store.list_all_member_mappings.return_value = []

    def _lb_row(self, lb_id, vip):
        row = MagicMock()
        row.octavia_id = lb_id
        row.vip = vip
        return row

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "__init__", return_value=None
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    def test_role_hook_runs_when_external_active_standby(self):
        """Gate ON: external + ACTIVE_STANDBY -> poll_cluster_roles is called and
        the mapped role operating_status is pushed for the LB's VIP."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-as-1", "10.0.0.7"),
        ]

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            mock_poller.poll_cluster_roles.return_value = {"u": {"i": {}}}
            mock_poller.map_role_to_operating_status.return_value = "ONLINE"
            svc._run_one_cycle()

        mock_poller.poll_cluster_roles.assert_called_once_with(
            self.mock_strategy.api_client
        )
        # map called with the polled roles + the LB's VIP. External A/S keeps
        # the strict VIP-ownership check (require_vip_ownership=True).
        mock_poller.map_role_to_operating_status.assert_called_once_with(
            {"u": {"i": {}}}, "10.0.0.7", require_vip_ownership=True
        )
        # A push for the role-derived operating_status occurred for this lb.
        role_pushes = [
            c for c in mock_pusher.push_lb_status.call_args_list
            if c[0][0] == "lb-as-1"
        ]
        self.assertTrue(role_pushes, "role hook must push operating_status")

    def test_role_hook_push_uses_provisioning_status_none(self):
        """D-11: the role-hook push always passes provisioning_status=None."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-as-2", "10.0.0.8"),
        ]

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            mock_poller.poll_cluster_roles.return_value = {}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            svc._run_one_cycle()

        # Every push for this lb (base + role) must pass provisioning_status=None.
        pushes = [
            c for c in mock_pusher.push_lb_status.call_args_list
            if c[0][0] == "lb-as-2"
        ]
        self.assertTrue(pushes)
        for c in pushes:
            self.assertIsNone(
                c[1].get("provisioning_status"),
                "role hook must pass provisioning_status=None (D-11)",
            )
        # The role-derived OFFLINE was pushed.
        self.assertIn(
            "OFFLINE",
            [c[1].get("operating_status") for c in pushes],
        )

    def test_role_hook_skipped_when_topology_not_active_standby(self):
        """Gate OFF (default_topology=SINGLE): poll_cluster_roles is NOT called
        and the existing heartbeat behavior is unchanged."""
        svc = self._make_service()
        self.mock_conf.loxilb.default_topology = "SINGLE"
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-single", "10.0.0.9"),
        ]

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            svc._run_one_cycle()

        mock_poller.poll_cluster_roles.assert_not_called()
        # Base heartbeat unchanged: exactly one push (liveness ONLINE).
        self.assertEqual(mock_pusher.push_lb_status.call_count, 1)
        self.assertEqual(
            mock_pusher.push_lb_status.call_args[1].get("operating_status"),
            "ONLINE",
        )

    def test_role_hook_runs_when_amphora_style_active_standby(self):
        """09-05 (HA-AS-05): the role hook is now WIDENED to amphora_style +
        ACTIVE_STANDBY (was external-only in 07-04). The poller is fed a client
        whose endpoints are the TWO VM mgmt IPs and the mapped role
        operating_status is pushed (D-11 provisioning_status=None)."""
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.auto_heal_enabled = False  # isolate role-report
        self.mock_conf.loxilb.api_use_ssl = False
        self.mock_conf.loxilb.api_port = 11111
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-amph", "10.0.0.10"),
        ]

        probe_client = MagicMock()
        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher, patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ) as mock_build, patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_sdk_connection", return_value=MagicMock(),
        ), patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_server_group_for_lb", return_value=MagicMock(name="sg"),
        ):
            mock_poller.poll_cluster_roles.return_value = {"u": {"i": {}}}
            mock_poller.map_role_to_operating_status.return_value = "ONLINE"
            svc._run_one_cycle()

        # The amphora_style A/S branch built a 2-VM probe client and fed it.
        mock_build.assert_called_once_with("lb-amph")
        mock_poller.poll_cluster_roles.assert_called_once_with(probe_client)
        # D-11: every push for this lb passes provisioning_status=None.
        pushes = [
            c for c in mock_pusher.push_lb_status.call_args_list
            if c[0][0] == "lb-amph"
        ]
        self.assertTrue(pushes)
        for c in pushes:
            self.assertIsNone(c[1].get("provisioning_status"))

    def test_role_hook_skipped_for_single_flavor_amphora_style_lb(self):
        """Coexistence (Pitfall 4): on an amphora_style + ACTIVE_STANDBY-default
        cloud, a SINGLE-flavor LB (no anti-affinity server group) must NOT have
        its operating_status overridden by the A/S role mapping (which maps the
        non-MASTER standalone to OFFLINE and flips a healthy SINGLE LB OFFLINE).
        The role hook is skipped -> no probe client built, no role push."""
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.auto_heal_enabled = False
        self.mock_conf.loxilb.api_use_ssl = False
        self.mock_conf.loxilb.api_port = 11111
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-single", "10.0.0.10"),
        ]
        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=MagicMock()
        ) as mock_build, patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_sdk_connection", return_value=MagicMock(),
        ), patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_server_group_for_lb", return_value=None,  # SINGLE: no group
        ):
            svc._run_one_cycle()
        # SINGLE LB -> A/S role hook short-circuits before building a probe client
        # or polling cluster roles.
        mock_build.assert_not_called()
        mock_poller.poll_cluster_roles.assert_not_called()

    def test_build_pair_probe_client_endpoints_are_two_vm_ips(self):
        """09-05: the A/S probe client's endpoints are the BOTH VM mgmt IPs."""
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.api_use_ssl = False
        self.mock_conf.loxilb.api_port = 11111

        srv0 = MagicMock()
        srv1 = MagicMock()
        client = MagicMock()
        with patch(
            "octavia_loxilb_driver.common.heartbeat_service.openstack_sdk_utils"
        ) as mock_sdk, patch(
            "octavia_loxilb_driver.common.heartbeat_service.LoxiLBAPIClient",
            return_value=client,
        ) as mock_client_cls:
            mock_sdk.get_sdk_connection.return_value = MagicMock()
            mock_sdk.list_loxilb_servers_for_lb.return_value = [srv0, srv1]
            mock_sdk.get_server_ip.side_effect = ["10.0.0.21", "10.0.0.22"]

            result = svc._build_pair_probe_client("lb-pair")

        self.assertIs(result, client)
        # CR-01: endpoints scoped to BOTH VM mgmt IPs AT CONSTRUCTION via
        # endpoints_override (NOT a post-construction .endpoints override, which
        # would let the connect-time GET /version hit localhost:11111 first ->
        # tenacity retry storm).
        mock_client_cls.assert_called_once()
        eps_arg = mock_client_cls.call_args.kwargs["endpoints_override"]
        self.assertEqual(
            sorted(eps_arg),
            ["http://10.0.0.21:11111", "http://10.0.0.22:11111"],
        )

    def test_role_hook_poll_failure_isolated_does_not_crash_loop(self):
        """Degrade-never-crash: poll_cluster_roles raising is caught (WARNING),
        the loop continues, and the already-pushed base LB heartbeat is
        unaffected."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-boom", "10.0.0.11"),
        ]

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            mock_poller.poll_cluster_roles.side_effect = RuntimeError("nodes down")
            # Must NOT raise out of the cycle.
            svc._run_one_cycle()

        # Base LB-level heartbeat still pushed despite the role-hook failure.
        base_pushes = [
            c for c in mock_pusher.push_lb_status.call_args_list
            if c[0][0] == "lb-boom"
            and c[1].get("operating_status") == "ONLINE"
        ]
        self.assertTrue(
            base_pushes,
            "base LB heartbeat must survive a role-hook poll failure",
        )

    def test_role_hook_failure_in_one_lb_does_not_stop_next_lb(self):
        """A role-hook failure on one LB must not suppress the next LB's cycle
        (per-LB isolation)."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-x", "10.0.0.12"),
            self._lb_row("lb-y", "10.0.0.13"),
        ]

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher:
            mock_poller.poll_cluster_roles.side_effect = RuntimeError("boom")
            svc._run_one_cycle()

        pushed_ids = {
            c[0][0] for c in mock_pusher.push_lb_status.call_args_list
        }
        self.assertIn("lb-x", pushed_ids)
        self.assertIn("lb-y", pushed_ids)

    def test_enumerate_lb_vips_unions_same_source_as_enumerate_lb_ids(self):
        """WR-02: under the bug-#46 scenario (no loadbalancer-type store rows,
        but the strategy enumerates a live LB) _enumerate_lb_vips must still
        resolve the VIP — via the Octavia DB fallback — so the role hook is NOT
        silently a no-op for that LB.

        Pre-fix _enumerate_lb_vips read ONLY the store, returned {}, and the
        cluster-role operating_status was never pushed for strategy-only LBs.
        """
        svc = self._make_service()
        # Bug-#46 reality: zero loadbalancer-type mapping rows...
        self.mock_store.list_all_lb_mappings.return_value = []
        # ...but the strategy knows the live LB (same union source as
        # _enumerate_lb_ids).
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-46"}

        # DB fallback resolves the VIP for the strategy-only LB.
        with patch.object(
            svc, "_lb_vip_from_db", return_value="10.0.0.42"
        ) as mock_db_vip:
            vips = svc._enumerate_lb_vips()

        mock_db_vip.assert_called_once_with("lb-46")
        self.assertEqual(vips, {"lb-46": "10.0.0.42"})

    def test_enumerate_lb_vips_skips_lb_when_vip_unresolvable(self):
        """WR-02 degrade: an enumerated lb_id whose VIP resolves nowhere
        (store + DB both empty) is skipped (no entry) rather than crashing."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = []
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-no-vip"}

        with patch.object(svc, "_lb_vip_from_db", return_value=None):
            vips = svc._enumerate_lb_vips()

        self.assertEqual(vips, {})

    def test_enumerate_lb_vips_prefers_store_vip_over_db(self):
        """WR-02: when the store HAS a VIP for an lb_id, the DB fallback is not
        consulted for it (store is source 1, DB is the fallback)."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-store", "10.0.0.5"),
        ]
        self.mock_strategy.list_live_lb_ids.return_value = {"lb-store"}

        with patch.object(svc, "_lb_vip_from_db") as mock_db_vip:
            vips = svc._enumerate_lb_vips()

        mock_db_vip.assert_not_called()
        self.assertEqual(vips, {"lb-store": "10.0.0.5"})


class TestRoleHookGate(unittest.TestCase):
    """09-05 (HA-AS-05): _role_hook_enabled widened to amphora_style + A/S."""

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        self.heartbeat_service = heartbeat_service
        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        self.mock_strategy = MagicMock()
        self.mock_store = MagicMock()

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "__init__", return_value=None
        ):
            return self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )

    def test_gate_on_external_active_standby(self):
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "external"
        self.mock_conf.loxilb.default_topology = "ACTIVE_STANDBY"
        self.assertTrue(svc._role_hook_enabled())

    def test_gate_on_amphora_style_active_standby(self):
        """NEW disjunct (09-05): amphora_style + ACTIVE_STANDBY -> True."""
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.default_topology = "ACTIVE_STANDBY"
        self.assertTrue(svc._role_hook_enabled())

    def test_gate_off_amphora_style_single(self):
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.default_topology = "SINGLE"
        self.assertFalse(svc._role_hook_enabled())

    def test_gate_off_external_single(self):
        svc = self._make_service()
        self.mock_conf.loxilb.deployment_topology = "external"
        self.mock_conf.loxilb.default_topology = "SINGLE"
        self.assertFalse(svc._role_hook_enabled())

    def test_gate_conf_error_returns_false(self):
        """try/except guard preserved: a conf error returns False (hook off)."""
        svc = self._make_service()
        bad = MagicMock()
        type(bad.loxilb).deployment_topology = property(
            lambda self: (_ for _ in ()).throw(RuntimeError("no opt"))
        )
        svc.conf = bad
        self.assertFalse(svc._role_hook_enabled())


class TestHeartbeatAutoHeal(unittest.TestCase):
    """09-05 (HA-AS-05 / D-07): config-gated idempotent auto-heal branch.

    When the role hook is ON for amphora_style + ACTIVE_STANDBY and the cistate
    poll shows a dead node AND auto_heal_enabled is True, the heartbeat triggers
    strategy.failover_pair(lb_id, dead_idx) exactly once. It is idempotent on a
    healthy pair, gated off by auto_heal_enabled=False, converges on the SAME
    failover_pair method, and NEVER touches provisioning_status (D-11).
    """

    def setUp(self):
        from octavia_loxilb_driver.common import heartbeat_service
        from octavia_loxilb_driver.ha import cistate_poller  # noqa: F401
        self.heartbeat_service = heartbeat_service

        self.mock_conf = MagicMock()
        self.mock_conf.loxilb.heartbeat_interval = 30
        self.mock_conf.loxilb.deployment_topology = "amphora_style"
        self.mock_conf.loxilb.default_topology = "ACTIVE_STANDBY"
        self.mock_conf.loxilb.auto_heal_enabled = True
        # debug round2-autoheal-latency: the auto-heal rebuild's BFD wait is
        # bounded by this (far below vm_boot_timeout) so a never-establishing
        # BFD session cannot block the single-threaded loop for the full 600s.
        self.mock_conf.loxilb.auto_heal_bfd_timeout = 120
        self.mock_conf.loxilb.api_use_ssl = False
        self.mock_conf.loxilb.api_port = 11111

        self.mock_strategy = MagicMock()
        self.mock_strategy.api_client = MagicMock()
        self.mock_strategy.config = self.mock_conf.loxilb
        self.mock_strategy.heartbeat.return_value = "ONLINE"
        self.mock_strategy.member_health.return_value = {}
        self.mock_strategy.list_live_lb_ids.return_value = set()

        self.mock_store = MagicMock()
        self.mock_store.list_all_member_mappings.return_value = []

        # Per-LB topology guard (coexistence / Pitfall 4): the A/S heartbeat work
        # (role hook, VIP reconcile, auto-heal) only runs for LBs that carry the
        # driver-created anti-affinity server group (loxilb-as-{lb_id}). Default
        # this class to "group present" (a real A/S LB); the SINGLE-skip path is
        # asserted explicitly below.
        sg_patch = patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_server_group_for_lb",
            return_value=MagicMock(name="server_group"),
        )
        conn_patch = patch.object(
            self.heartbeat_service.openstack_sdk_utils,
            "get_sdk_connection",
            return_value=MagicMock(name="sdk_conn"),
        )
        self.mock_get_sg = sg_patch.start()
        conn_patch.start()
        self.addCleanup(sg_patch.stop)
        self.addCleanup(conn_patch.stop)

    def _lb_row(self, lb_id, vip):
        row = MagicMock()
        row.octavia_id = lb_id
        row.vip = vip
        return row

    def _make_service(self):
        with patch.object(
            self.heartbeat_service.cotyledon.Service, "__init__", return_value=None
        ):
            svc = self.heartbeat_service.HeartbeatService(
                0, self.mock_conf, self.mock_strategy, self.mock_store
            )
        import threading
        if not hasattr(svc, "_stop_event"):
            svc._stop_event = threading.Event()
        return svc

    def test_auto_heal_skipped_for_single_flavor_lb_no_server_group(self):
        """Coexistence (Pitfall 4): a SINGLE-flavor LB has NO anti-affinity server
        group, so it must NEVER be A/S-auto-healed even when the cloud
        default_topology is ACTIVE_STANDBY -- failover_pair is never called
        (otherwise it rebuilds a phantom node into a nonexistent group ->
        scheduler_hints group=None -> Nova 400, pinning the SINGLE LB in ERROR)."""
        self.mock_get_sg.return_value = None  # SINGLE LB: no server group
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-single", "10.0.0.7"),
        ]
        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ), patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=MagicMock()
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=1
        ):
            svc._run_one_cycle()
        self.mock_strategy.failover_pair.assert_not_called()

    def test_auto_heal_triggers_failover_pair_on_dead_node(self):
        """A dead node + auto_heal_enabled=True -> failover_pair called once."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-dead", "10.0.0.7"),
        ]
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=1
        ):
            mock_poller.poll_cluster_roles.return_value = {"u": {"i": {}}}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            svc._run_one_cycle()

        # debug round2-autoheal-latency: the auto-heal call MUST pass a bounded
        # bfd_timeout so a never-establishing BFD session does not block the
        # single-threaded HeartbeatService loop for the full vm_boot_timeout
        # (which starved round-2 dead-node detection ~10 min live).
        self.mock_strategy.failover_pair.assert_called_once_with(
            "lb-dead", 1, bfd_timeout=120
        )

    def test_auto_heal_passes_bounded_bfd_timeout(self):
        """debug round2-autoheal-latency: failover_pair is called with the
        configured auto_heal_bfd_timeout, NOT the full vm_boot_timeout, so the
        synchronous rebuild cannot stall the detection loop for ~10 min."""
        self.mock_conf.loxilb.auto_heal_bfd_timeout = 90
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-bound", "10.0.0.9"),
        ]
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=0
        ):
            mock_poller.poll_cluster_roles.return_value = {"u": {"i": {}}}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            svc._run_one_cycle()

        _, kwargs = self.mock_strategy.failover_pair.call_args
        self.assertEqual(kwargs.get("bfd_timeout"), 90)

    def test_auto_heal_noop_on_healthy_pair(self):
        """Idempotence: a healthy pair (no dead node) -> failover_pair NOT called."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-ok", "10.0.0.8"),
        ]
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=None  # healthy -> no dead idx
        ):
            mock_poller.poll_cluster_roles.return_value = {"u": {"i": {}}}
            mock_poller.map_role_to_operating_status.return_value = "ONLINE"
            svc._run_one_cycle()

        self.mock_strategy.failover_pair.assert_not_called()

    def test_auto_heal_gated_off_when_disabled(self):
        """auto_heal_enabled=False -> failover_pair NOT called even with a dead
        node (operator deferral, D-07)."""
        svc = self._make_service()
        self.mock_conf.loxilb.auto_heal_enabled = False
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-deferred", "10.0.0.9"),
        ]
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=0
        ):
            mock_poller.poll_cluster_roles.return_value = {}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            svc._run_one_cycle()

        self.mock_strategy.failover_pair.assert_not_called()

    def test_auto_heal_never_touches_provisioning_status(self):
        """D-11: the auto-heal/heartbeat path NEVER passes a non-None
        provisioning_status (the rebuild path owns status)."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-d11", "10.0.0.10"),
        ]
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ) as mock_pusher, patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=1
        ):
            mock_poller.poll_cluster_roles.return_value = {}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            svc._run_one_cycle()

        for c in mock_pusher.push_lb_status.call_args_list:
            self.assertIsNone(c[1].get("provisioning_status"))

    def test_auto_heal_failure_isolated_does_not_crash_loop(self):
        """A failover_pair raising must not crash the cycle (degrade-never-crash)."""
        svc = self._make_service()
        self.mock_store.list_all_lb_mappings.return_value = [
            self._lb_row("lb-boom", "10.0.0.11"),
        ]
        self.mock_strategy.failover_pair.side_effect = RuntimeError("rebuild boom")
        probe_client = MagicMock()

        with patch(
            "octavia_loxilb_driver.ha.cistate_poller"
        ) as mock_poller, patch(
            "octavia_loxilb_driver.common.heartbeat_service.status_pusher"
        ), patch.object(
            svc, "_build_pair_probe_client", return_value=probe_client
        ), patch.object(
            svc, "_detect_dead_node_idx", return_value=1
        ):
            mock_poller.poll_cluster_roles.return_value = {}
            mock_poller.map_role_to_operating_status.return_value = "OFFLINE"
            # Must NOT raise out of the cycle.
            svc._run_one_cycle()
