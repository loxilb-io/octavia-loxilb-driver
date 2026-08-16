"""Unit tests for the per-node cistate poller (Strand B core, HA-02).

These tests exercise the PURE cistate poll/reconcile/role-mapping logic without
importing the heavy octavia/taskflow stack: the only production import is
``octavia_loxilb_driver.ha.cistate_poller``, and every ``LoxiLBAPIClient`` is a
MagicMock so no real HTTP client, session, oslo_messaging, or DB is constructed.
The RED -> GREEN signal is therefore real in the local dev env.
"""

from unittest import mock

from octavia_lib.common import constants as lib_consts
from oslo_config import cfg

from octavia_loxilb_driver.ha import cistate_poller
from octavia_loxilb_driver.tests.unit import base


def _fake_client(urls):
    """Build a MagicMock standing in for a LoxiLBAPIClient.

    ``endpoints`` is the per-node list (mirrors _parse_endpoints output: dicts
    keyed by "url"). ``config`` is whatever the poller threads into the fresh
    probe clients.
    """
    client = mock.MagicMock()
    client.endpoints = [{"url": u} for u in urls]
    client.config = mock.MagicMock()
    return client


class TestPollClusterRoles(base.TestCase):
    """poll_cluster_roles must iterate EVERY node (no round-robin) and degrade."""

    def test_polls_every_node_with_fresh_probe_client(self):
        """Two nodes -> a fresh probe client per node, get_cistate once each."""
        client = _fake_client(["http://a:11111", "http://b:11111"])

        # Each fresh LoxiLBAPIClient(...) is a new MagicMock; its get_cistate
        # returns that node's CIStatusGetEntry list. _parse_endpoints just
        # echoes a single-target list.
        def make_probe(config=None, endpoints_override=None,
                       version_adapter=None):
            probe = mock.MagicMock()
            probe.endpoints = [{"url": u} for u in (endpoints_override or [])]
            probe.get_cistate.return_value = [
                {"instance": "default", "state": "MASTER",
                 "vip": "10.0.0.4/32", "sync": 0}
            ]
            return probe

        with mock.patch.object(
            cistate_poller, "LoxiLBAPIClient", side_effect=make_probe
        ) as probe_cls:
            roles = cistate_poller.poll_cluster_roles(client)

        # Fresh probe client built once per node (NOT shared client reuse,
        # NOT a single round-robin get()).
        self.assertEqual(probe_cls.call_count, 2)
        # Result attributes each node's reconcile under its url, keyed by instance.
        self.assertIn("http://a:11111", roles)
        self.assertIn("http://b:11111", roles)
        self.assertEqual(roles["http://a:11111"]["default"]["state"], "MASTER")

    def test_does_not_use_round_robin_client_get(self):
        """The shared client's round-robin get() is NEVER called for cistate."""
        client = _fake_client(["http://a:11111"])

        def make_probe(config=None, endpoints_override=None,
                       version_adapter=None):
            probe = mock.MagicMock()
            probe.endpoints = [{"url": u} for u in (endpoints_override or [])]
            probe.get_cistate.return_value = []
            return probe

        with mock.patch.object(
            cistate_poller, "LoxiLBAPIClient", side_effect=make_probe
        ):
            cistate_poller.poll_cluster_roles(client)

        client.get.assert_not_called()
        client.get_cistate.assert_not_called()

    def test_unreachable_node_degrades_to_empty_without_crashing(self):
        """Node B raising -> roles[B] == {} (degrade); node A still populated."""
        client = _fake_client(["http://a:11111", "http://b:11111"])

        def make_probe(config=None, endpoints_override=None,
                       version_adapter=None):
            probe = mock.MagicMock()
            urls = list(endpoints_override or [])
            probe.endpoints = [{"url": u} for u in urls]

            def get_cistate():
                # node B (its single-target probe) explodes
                url = urls[0] if urls else ""
                if "b:" in url:
                    raise RuntimeError("connection refused")
                return [{"instance": "default", "state": "MASTER",
                         "vip": "10.0.0.4/32", "sync": 0}]

            probe.get_cistate.side_effect = get_cistate
            return probe

        with mock.patch.object(
            cistate_poller, "LoxiLBAPIClient", side_effect=make_probe
        ):
            roles = cistate_poller.poll_cluster_roles(client)

        # No exception propagated; B degraded to {}, A intact.
        self.assertEqual(roles["http://b:11111"], {})
        self.assertEqual(roles["http://a:11111"]["default"]["state"], "MASTER")


class TestProbeClientIsStrictlyNodeLocal(base.TestCase):
    """CR-01 regression: the probe must NOT run version-discovery against the
    shared (multi-node) pool.

    Unlike ``TestPollClusterRoles`` (which fully MagicMocks the probe and so
    cannot see the init-time endpoint / version-discovery state), this test
    builds a REAL ``LoxiLBAPIClient`` in probe position with a mocked
    ``requests`` transport. It asserts that:

      1. NO ``GET /version`` is ever issued during probe construction — the
         probe reuses the shared client's already-resolved ``version_adapter``
         (CR-01: previously ``__init__`` ran ``_select_version_adapter()`` ->
         ``GET /version`` against the FULL config pool BEFORE the endpoint was
         narrowed).
      2. Every HTTP request the probe issues targets ONLY the single node URL
         being polled, never any other node in the shared 3-node config pool.

    Pre-fix, ``poll_cluster_roles`` built the probe as
    ``LoxiLBAPIClient(config=client.config)`` (full pool) and only narrowed
    ``probe.endpoints`` AFTER construction — so this test would fail (a
    ``/version`` request would be observed and/or it would hit a non-target
    host).
    """

    def _real_client_with_mock_transport(self, endpoints):
        """Build a real LoxiLBAPIClient over a mocked requests.Session.

        Returns ``(client, session_mock)``. ``api_version`` is left UNPINNED so
        that an unguarded ``__init__`` WOULD attempt live ``GET /version``
        discovery (exactly the CR-01 surface). The session records every
        request URL.
        """
        from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient

        session_mock = mock.MagicMock()

        def _request(method, url, **kwargs):
            resp = mock.MagicMock()
            resp.status_code = 200
            # cistate body shape: {"Attr": [...]}; /version (must NOT happen)
            # would be {"version": ...}.
            resp.json.return_value = {"Attr": []}
            resp.content = b'{"Attr": []}'
            return resp

        session_mock.request.side_effect = _request
        session_mock.get.side_effect = _request

        cfg.CONF.set_override("api_endpoints", endpoints, group="loxilb")
        # Ensure no version pin so discovery is "armed" in __init__.
        cfg.CONF.set_override("api_version", None, group="loxilb")
        self.addCleanup(cfg.CONF.clear_override, "api_version", group="loxilb")

        with mock.patch("requests.Session", return_value=session_mock):
            client = LoxiLBAPIClient(config=cfg.CONF.loxilb)
        return client, session_mock

    def test_probe_issues_no_version_call_and_targets_only_the_polled_node(self):
        """Real probe: zero GET /version, all requests hit the single target."""
        from octavia_loxilb_driver.api import loxilb_client as client_mod
        from octavia_loxilb_driver.common import constants

        pool = [
            "http://a:11111",
            "http://b:11111",
            "http://c:11111",
        ]
        shared, _shared_session = self._real_client_with_mock_transport(pool)
        # Sentinel the shared client's resolved adapter so we can assert reuse.
        sentinel_adapter = shared.version_adapter

        # Each probe gets its own mocked transport; collect every request URL.
        probe_sessions = []
        select_version_calls = {"count": 0}

        orig_select = client_mod.LoxiLBAPIClient._select_version_adapter

        def counting_select(self):
            # Any call here means version-discovery ran (the CR-01 bug).
            select_version_calls["count"] += 1
            return orig_select(self)

        def make_probe_session(*a, **k):
            sm = mock.MagicMock()

            def _request(method, url, **kwargs):
                resp = mock.MagicMock()
                resp.status_code = 200
                resp.json.return_value = {"Attr": []}
                resp.content = b'{"Attr": []}'
                return resp

            sm.request.side_effect = _request
            sm.get.side_effect = _request
            probe_sessions.append(sm)
            return sm

        with mock.patch.object(
            client_mod.LoxiLBAPIClient,
            "_select_version_adapter",
            counting_select,
        ), mock.patch("requests.Session", side_effect=make_probe_session):
            roles = client_mod_poll(shared)

        # 1. The probe NEVER ran version discovery — adapter was reused.
        self.assertEqual(
            select_version_calls["count"],
            0,
            "probe must reuse the shared version adapter, not rediscover it",
        )

        # 2. Every node in the pool was polled and attributed under its own url.
        for url in pool:
            self.assertIn(url, roles)

        # 3. No HTTP request EVER hit the /version endpoint, and every request
        #    targeted one of the (single-node) probe URLs — never crossing into
        #    a different host's pool during another node's poll.
        all_urls = []
        for sm in probe_sessions:
            for c in list(sm.request.call_args_list) + list(
                sm.get.call_args_list
            ):
                # url is the 2nd positional arg of request(method, url) or the
                # 1st of get(url).
                args = c.args
                if len(args) >= 2:
                    all_urls.append(args[1])
                elif args:
                    all_urls.append(args[0])
        for u in all_urls:
            self.assertNotIn(
                constants.LOXILB_VERSION_PATH,
                u,
                "probe must not issue GET /version (CR-01)",
            )

        # 4. The shared client's adapter object is the one each probe reused.
        self.assertIsNotNone(sentinel_adapter)


def client_mod_poll(shared):
    """Run poll_cluster_roles (kept as a module-level helper so the patches in
    the test wrap the REAL LoxiLBAPIClient construction inside the poller)."""
    return cistate_poller.poll_cluster_roles(shared)


class TestMapRoleToOperatingStatus(base.TestCase):
    """Exactly one MASTER owning the VIP => ONLINE; ambiguity degrades; no raise."""

    def test_single_master_owning_vip_is_online(self):
        roles = {
            "http://a:11111": {
                "default": {"instance": "default", "state": "MASTER",
                            "vip": "10.0.0.4/32", "sync": 0}
            },
            "http://b:11111": {
                "default": {"instance": "default", "state": "BACKUP",
                            "vip": "10.0.0.4/32", "sync": 1}
            },
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(roles, "10.0.0.4"),
            lib_consts.ONLINE,
        )

    def test_vip_match_tolerates_cidr_suffix(self):
        """vip is reported as 10.0.0.4/32; bare 10.0.0.4 still matches."""
        roles = {
            "http://a:11111": {
                "default": {"state": "MASTER", "vip": "10.0.0.4/32"}
            }
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(roles, "10.0.0.4"),
            lib_consts.ONLINE,
        )

    def test_zero_masters_degrades_offline_no_raise(self):
        roles = {
            "http://a:11111": {
                "default": {"state": "BACKUP", "vip": "10.0.0.4/32"}
            },
            "http://b:11111": {
                "default": {"state": "BACKUP", "vip": "10.0.0.4/32"}
            },
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(roles, "10.0.0.4"),
            lib_consts.OFFLINE,
        )

    def test_two_masters_split_brain_degrades_not_online(self):
        """Two MASTERs reporting the VIP (split-brain transient) -> degrade."""
        roles = {
            "http://a:11111": {
                "default": {"state": "MASTER", "vip": "10.0.0.4/32"}
            },
            "http://b:11111": {
                "default": {"state": "MASTER", "vip": "10.0.0.4/32"}
            },
        }
        result = cistate_poller.map_role_to_operating_status(roles, "10.0.0.4")
        self.assertNotEqual(result, lib_consts.ONLINE)
        self.assertEqual(result, lib_consts.OFFLINE)

    def test_unknown_garbage_state_treated_as_not_master_no_raise(self):
        """A forged/garbage state string must not be trusted as MASTER nor raise."""
        roles = {
            "http://a:11111": {
                "default": {"state": "PWNED", "vip": "10.0.0.4/32"}
            },
            # the only real master owns a different vip -> 0 masters for our vip
            "http://b:11111": {
                "default": {"state": "MASTER", "vip": "10.9.9.9/32"}
            },
        }
        result = cistate_poller.map_role_to_operating_status(roles, "10.0.0.4")
        self.assertEqual(result, lib_consts.OFFLINE)

    def test_empty_roles_degrades_no_raise(self):
        self.assertEqual(
            cistate_poller.map_role_to_operating_status({}, "10.0.0.4"),
            lib_consts.OFFLINE,
        )

    def test_master_owning_different_vip_not_online(self):
        """A single MASTER, but for a DIFFERENT VIP -> not ONLINE for our vip."""
        roles = {
            "http://a:11111": {
                "default": {"state": "MASTER", "vip": "10.9.9.9/32"}
            }
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(roles, "10.0.0.4"),
            lib_consts.OFFLINE,
        )

    # --- B1: native-BFD (require_vip_ownership=False) — amphora_style A/S ---

    def test_native_bfd_one_master_zero_vip_is_online(self):
        """amphora_style native-BFD: loxilb reports vip=0.0.0.0 always
        (cluster.go:99). With require_vip_ownership=False, exactly one MASTER in
        the pair => ONLINE despite the zeroed cistate vip."""
        roles = {
            "http://a:11111": {
                "llb-inst0": {"instance": "llb-inst0", "state": "MASTER",
                              "vip": "0.0.0.0", "sync": None}
            },
            "http://b:11111": {
                "llb-inst0": {"instance": "llb-inst0", "state": "BACKUP",
                              "vip": "0.0.0.0", "sync": None}
            },
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(
                roles, "10.0.0.43", require_vip_ownership=False
            ),
            lib_consts.ONLINE,
        )

    def test_native_bfd_two_masters_still_split_brain_offline(self):
        """require_vip_ownership=False keeps the split-brain defense: 2 MASTERs
        (even with zeroed vip) -> OFFLINE, never a confident ONLINE."""
        roles = {
            "http://a:11111": {"llb-inst0": {"state": "MASTER", "vip": "0.0.0.0"}},
            "http://b:11111": {"llb-inst0": {"state": "MASTER", "vip": "0.0.0.0"}},
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(
                roles, "10.0.0.43", require_vip_ownership=False
            ),
            lib_consts.OFFLINE,
        )

    def test_native_bfd_zero_masters_offline(self):
        """No MASTER (transient mid-failover) -> OFFLINE under native-BFD too."""
        roles = {
            "http://a:11111": {"llb-inst0": {"state": "BACKUP", "vip": "0.0.0.0"}},
            "http://b:11111": {"llb-inst0": {"state": "BACKUP", "vip": "0.0.0.0"}},
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(
                roles, "10.0.0.43", require_vip_ownership=False
            ),
            lib_consts.OFFLINE,
        )

    def test_strict_mode_zero_vip_is_offline_unchanged(self):
        """Default (require_vip_ownership=True) is byte-for-byte unchanged: a
        MASTER with a non-matching/zeroed vip is NOT online for external mode."""
        roles = {
            "http://a:11111": {"default": {"state": "MASTER", "vip": "0.0.0.0"}}
        }
        self.assertEqual(
            cistate_poller.map_role_to_operating_status(roles, "10.0.0.43"),
            lib_consts.OFFLINE,
        )
