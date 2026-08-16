"""Unit tests for lb_to_loxilb_service_from_dict() dict-native adapter (Plan 04-07 Task 1).

This adapter is the dict/ORM-native entry point used by sub-drivers that receive
plain dicts or ORM objects rather than pre-built Pydantic intent models. It must
produce a plain wire-format dict ({"serviceArguments", "endpoints"}) that the
api_client accepts — protocol must be the collapsed string value, NOT an enum.
"""

import unittest
from unittest import mock

from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service,
    lb_to_loxilb_service_from_dict,
    nat_mode_to_loxilb_int,
)


class TestLbToLoxilbServiceFromDict(unittest.TestCase):
    """Behavioral tests for the dict-native LB translator adapter."""

    def test_returns_plain_wire_dict(self):
        """Returns a dict (not a LoadbalanceEntry) with serviceArguments + endpoints."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "project_id": "p1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        self.assertIsInstance(result, dict)
        self.assertIn("serviceArguments", result)
        self.assertIn("endpoints", result)

    def test_external_ip_from_vip_address(self):
        """externalIP is taken from loadbalancer vip_address."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        self.assertEqual(result["serviceArguments"]["externalIP"], "10.0.0.1")

    def test_external_ip_from_nested_vip(self):
        """externalIP falls back to nested vip.ip_address."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip": {"ip_address": "10.0.0.9"}},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        self.assertEqual(result["serviceArguments"]["externalIP"], "10.0.0.9")

    def test_http_protocol_collapses_to_tcp_string(self):
        """HTTP collapses to the plain string 'tcp' (not an enum)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        proto = result["serviceArguments"]["protocol"]
        self.assertEqual(proto, "tcp")
        self.assertIsInstance(proto, str)

    def test_udp_protocol_collapses_to_udp_string(self):
        """UDP collapses to the plain string 'udp'."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "UDP", "protocol_port": 53},
        )
        self.assertEqual(result["serviceArguments"]["protocol"], "udp")

    def test_port_is_int(self):
        """port is emitted as an int."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": "8080"},
        )
        self.assertEqual(result["serviceArguments"]["port"], 8080)
        self.assertIsInstance(result["serviceArguments"]["port"], int)

    def test_name_defaults_to_lb_id(self):
        """serviceArguments.name defaults to the LB id for traceability."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-xyz", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        self.assertEqual(result["serviceArguments"]["name"], "lb-xyz")

    def test_returned_dict_is_mutable(self):
        """Caller (loadbalancer_driver.create) overwrites name -> dict must be mutable."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        result["serviceArguments"]["name"] = "override"
        self.assertEqual(result["serviceArguments"]["name"], "override")

    def test_handles_orm_like_objects(self):
        """Accepts ORM-like objects (attribute access) for both lb and listener."""

        class _LB:
            id = "lb-orm"
            vip_address = "10.0.0.2"

        class _Listener:
            protocol = "HTTPS"
            protocol_port = 443

        result = lb_to_loxilb_service_from_dict(_LB(), _Listener())
        self.assertEqual(result["serviceArguments"]["externalIP"], "10.0.0.2")
        self.assertEqual(result["serviceArguments"]["port"], 443)
        self.assertEqual(result["serviceArguments"]["protocol"], "tcp")

    def test_existing_lb_to_loxilb_service_still_present(self):
        """The Pydantic-path translator remains importable (no regression)."""
        self.assertTrue(callable(lb_to_loxilb_service))

    # ------------------------------------------------------------- endpoints

    def test_no_pool_yields_empty_endpoints(self):
        """With no pool reachable, endpoints is an empty list (listener-create path)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
        )
        self.assertEqual(result["endpoints"], [])

    def test_explicit_pool_members_become_endpoints(self):
        """Explicit pool members are enumerated into LoxiLB endpoint dicts."""
        pool = {
            "lb_algorithm": "ROUND_ROBIN",
            "members": [
                {"address": "10.0.1.1", "protocol_port": 80, "weight": 1},
                {"address": "10.0.1.2", "protocol_port": 80, "weight": 2},
            ],
        }
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        eps = result["endpoints"]
        self.assertEqual(len(eps), 2)
        self.assertEqual(eps[0]["endpointIP"], "10.0.1.1")
        self.assertEqual(eps[1]["weight"], 2)

    def test_member_address_field_fallback(self):
        """Member address falls back from ip_address to address."""
        pool = {"members": [{"ip_address": "10.0.2.1", "protocol_port": 8080}]}
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["endpoints"][0]["endpointIP"], "10.0.2.1")

    def test_exclude_member_id_drops_member(self):
        """exclude_member_id removes the matching member (member-delete recompute)."""
        pool = {
            "members": [
                {"id": "m1", "address": "10.0.1.1", "protocol_port": 80},
                {"id": "m2", "address": "10.0.1.2", "protocol_port": 80},
            ]
        }
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
            exclude_member_id="m1",
        )
        eps = result["endpoints"]
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]["endpointIP"], "10.0.1.2")

    def test_disabled_member_skipped(self):
        """Administratively-disabled members are skipped."""
        pool = {
            "members": [
                {"address": "10.0.1.1", "protocol_port": 80, "enabled": False},
                {"address": "10.0.1.2", "protocol_port": 80, "enabled": True},
            ]
        }
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        eps = result["endpoints"]
        self.assertEqual(len(eps), 1)
        self.assertEqual(eps[0]["endpointIP"], "10.0.1.2")

    def test_sel_from_pool_algorithm(self):
        """sel is derived from the pool lb_algorithm."""
        pool = {"lb_algorithm": "SOURCE_IP", "members": []}
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["serviceArguments"]["sel"], 3)

    def test_pool_resolved_from_listener_default_pool(self):
        """When pool arg is None, resolves from listener.default_pool."""
        listener = {
            "protocol": "HTTP",
            "protocol_port": 80,
            "default_pool": {
                "members": [{"address": "10.0.3.1", "protocol_port": 80}]
            },
        }
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            listener,
        )
        self.assertEqual(result["endpoints"][0]["endpointIP"], "10.0.3.1")

    def test_orm_shape_members(self):
        """Members exposed as ORM objects are enumerated correctly."""

        class _M:
            def __init__(self, addr, port):
                self.address = addr
                self.protocol_port = port
                self.weight = 1
                self.enabled = True
                self.id = None

        class _Pool:
            members = [_M("10.0.4.1", 80)]
            lb_algorithm = "ROUND_ROBIN"

        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=_Pool(),
        )
        self.assertEqual(result["endpoints"][0]["endpointIP"], "10.0.4.1")

    # --------------------------------------------------------- #36(III) NAT mode

    def test_no_nat_mode_omits_mode_field(self):
        """#36(III): without nat_mode the rule omits 'mode' (loxilb default)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
        )
        self.assertNotIn("mode", result["serviceArguments"])

    def test_nat_mode_fullnat_sets_mode_2(self):
        """#36(III): FULLNAT -> serviceArguments.mode == 2."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            nat_mode="FULLNAT",
        )
        self.assertEqual(result["serviceArguments"]["mode"], 2)

    def test_nat_mode_mapping(self):
        """#36(III): nat_mode_to_loxilb_int maps the config choices + SNAT->fullnat."""
        self.assertEqual(nat_mode_to_loxilb_int("DNAT"), 0)
        self.assertEqual(nat_mode_to_loxilb_int("ONEARM"), 1)
        self.assertEqual(nat_mode_to_loxilb_int("FULLNAT"), 2)
        self.assertEqual(nat_mode_to_loxilb_int("SNAT"), 2)
        self.assertEqual(nat_mode_to_loxilb_int("snat"), 2)  # case-insensitive
        self.assertIsNone(nat_mode_to_loxilb_int(None))
        self.assertEqual(nat_mode_to_loxilb_int("bogus"), 2)  # safe fallback

    # --------------------------------- #36 cross-subnet: l2_aap forces ONEARM
    #
    # Root cause: under vip_mode=l2_aap with VIP and members on separate
    # router-joined subnets, FULLNAT (mode=2) source-NATs toward the backend
    # using the VIP as the SNAT source. The backend's SYN-ACK is then routed to
    # the VIP-subnet gateway and never returns through the Neutron router to
    # loxilb -> handshake stalls. ONEARM (mode=1) SNATs to loxilb's egress
    # (member-subnet) NIC IP so the reply returns L2 directly -> HTTP 200.
    # The fix forces onearm for l2_aap regardless of operator nat_mode.

    def test_l2_aap_forces_onearm_mode(self):
        """vip_mode=l2_aap forces serviceArguments.mode == 1 (onearm)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            vip_mode="l2_aap",
        )
        self.assertEqual(result["serviceArguments"]["mode"], 1)

    def test_l2_aap_overrides_explicit_fullnat_to_onearm(self):
        """l2_aap forces onearm even when the operator explicitly set FULLNAT."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            nat_mode="FULLNAT",
            vip_mode="l2_aap",
        )
        self.assertEqual(result["serviceArguments"]["mode"], 1)

    def test_l2_aap_override_of_explicit_nat_mode_logs_warning(self):
        """Overriding an explicit non-ONEARM nat_mode under l2_aap logs a WARNING."""
        with mock.patch(
            "octavia_loxilb_driver.schema.translators.octavia_to_loxilb.LOG"
        ) as mock_log:
            lb_to_loxilb_service_from_dict(
                {"id": "lb-1", "vip_address": "10.0.0.1"},
                {"protocol": "TCP", "protocol_port": 80},
                nat_mode="FULLNAT",
                vip_mode="l2_aap",
            )
        self.assertTrue(
            mock_log.warning.called,
            "expected a WARNING when l2_aap overrides an explicit nat_mode",
        )
        warned = " ".join(str(a) for a in mock_log.warning.call_args[0])
        self.assertIn("loxilb:", warned)

    def test_l2_aap_with_no_nat_mode_does_not_warn(self):
        """l2_aap with no explicit operator nat_mode forces onearm WITHOUT a warning."""
        with mock.patch(
            "octavia_loxilb_driver.schema.translators.octavia_to_loxilb.LOG"
        ) as mock_log:
            result = lb_to_loxilb_service_from_dict(
                {"id": "lb-1", "vip_address": "10.0.0.1"},
                {"protocol": "TCP", "protocol_port": 80},
                vip_mode="l2_aap",
            )
        self.assertEqual(result["serviceArguments"]["mode"], 1)
        self.assertFalse(
            mock_log.warning.called,
            "no warning expected when operator did not set an explicit nat_mode",
        )

    def test_l2_aap_with_onearm_nat_mode_does_not_warn(self):
        """l2_aap + operator already set ONEARM -> onearm, no warning (no override)."""
        with mock.patch(
            "octavia_loxilb_driver.schema.translators.octavia_to_loxilb.LOG"
        ) as mock_log:
            result = lb_to_loxilb_service_from_dict(
                {"id": "lb-1", "vip_address": "10.0.0.1"},
                {"protocol": "TCP", "protocol_port": 80},
                nat_mode="ONEARM",
                vip_mode="l2_aap",
            )
        self.assertEqual(result["serviceArguments"]["mode"], 1)
        self.assertFalse(mock_log.warning.called)

    def test_bgp_vip_mode_honors_operator_nat_mode(self):
        """vip_mode=bgp keeps honoring the operator nat_mode (override scoped to l2_aap)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            nat_mode="FULLNAT",
            vip_mode="bgp",
        )
        self.assertEqual(result["serviceArguments"]["mode"], 2)

    # ----------------------------------------------- #42 per-endpoint HM probes
    #
    # When the resolved pool carries a healthmonitor, the dict-native translator
    # must emit per-endpoint liveness probe config so LoxiLB health-checks each
    # backend. Per-member monitor_port (octavia member.monitor_port, e.g. 9999)
    # must be honored as the endpoint probeport — the single service-level
    # probeport cannot express it. LoxiLB EndPoint schema field names:
    # probeType / probePort / probeReq / probeResp.

    def _hm_pool(self, hm, members):
        return {"lb_algorithm": "ROUND_ROBIN", "members": members, "healthmonitor": hm}

    def test_no_healthmonitor_emits_no_probe_fields(self):
        """Without a pool healthmonitor, endpoints carry NO probe fields (current behaviour)."""
        pool = {"members": [{"address": "10.0.1.1", "protocol_port": 80}]}
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        ep = result["endpoints"][0]
        self.assertNotIn("probeType", ep)
        self.assertNotIn("probePort", ep)

    def test_tcp_healthmonitor_emits_per_endpoint_probe(self):
        """A TCP HM emits probeType=tcp + probePort=target_port on each endpoint."""
        hm = {"type": "TCP", "delay": 5, "timeout": 3, "max_retries": 3}
        pool = self._hm_pool(
            hm, [{"address": "10.0.1.1", "protocol_port": 80}]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            pool=pool,
        )
        ep = result["endpoints"][0]
        self.assertEqual(ep["probeType"], "tcp")
        self.assertEqual(ep["probePort"], 80)

    def test_member_monitor_port_overrides_probe_port(self):
        """member.monitor_port (9999) is used as the endpoint probePort, not target_port."""
        hm = {"type": "TCP", "delay": 5, "timeout": 3, "max_retries": 3}
        pool = self._hm_pool(
            hm,
            [
                {"address": "10.0.1.1", "protocol_port": 80},
                {"address": "10.0.1.2", "protocol_port": 80, "monitor_port": 9999},
            ],
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            pool=pool,
        )
        eps = {e["endpointIP"]: e for e in result["endpoints"]}
        self.assertEqual(eps["10.0.1.1"]["probePort"], 80)
        self.assertEqual(eps["10.0.1.2"]["probePort"], 9999)

    def test_http_healthmonitor_emits_probereq_proberesp(self):
        """An HTTP HM emits probeType=http with probeReq (method+path) and probeResp."""
        hm = {
            "type": "HTTP",
            "delay": 5,
            "timeout": 3,
            "max_retries": 3,
            "http_method": "GET",
            "url_path": "/healthz",
            "expected_codes": "200",
        }
        pool = self._hm_pool(
            hm, [{"address": "10.0.1.1", "protocol_port": 80}]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        ep = result["endpoints"][0]
        self.assertEqual(ep["probeType"], "http")
        self.assertIn("/healthz", ep["probeReq"])
        self.assertEqual(ep["probeResp"], "200")

    def test_udp_connect_healthmonitor_emits_udp_probe(self):
        """A UDP-CONNECT HM (underscore canonical) emits probeType=udp (#35 maps)."""
        hm = {"type": "UDP_CONNECT", "delay": 5, "timeout": 3, "max_retries": 3}
        pool = self._hm_pool(
            hm, [{"address": "10.0.1.1", "protocol_port": 53}]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "UDP", "protocol_port": 53},
            pool=pool,
        )
        self.assertEqual(result["endpoints"][0]["probeType"], "udp")

    def test_hm_probe_on_orm_member_with_monitor_port(self):
        """ORM-shaped member with monitor_port attr -> endpoint probePort honors it."""

        class _M:
            address = "10.0.4.2"
            protocol_port = 80
            weight = 1
            enabled = True
            id = None
            monitor_port = 8888

        hm = {"type": "TCP", "delay": 5, "timeout": 3, "max_retries": 3}

        class _Pool:
            members = [_M()]
            lb_algorithm = "ROUND_ROBIN"
            healthmonitor = hm

        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            pool=_Pool(),
        )
        self.assertEqual(result["endpoints"][0]["probePort"], 8888)

    def test_bgp_vip_mode_does_not_force_onearm(self):
        """vip_mode=bgp with no nat_mode omits mode (no forced onearm)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            vip_mode="bgp",
        )
        self.assertNotIn("mode", result["serviceArguments"])

    # --------------------------------- VIP-01/D-01/D-04: single-source bgp flag
    #
    # The translator is the SINGLE source of serviceArguments.bgp. Every
    # sub-driver POST path (member/pool/listener/lb) derives the flag here so it
    # can never diverge from `mode`/vip_mode again.

    def test_bgp_vip_mode_sets_service_bgp_true(self):
        """VIP-01: vip_mode=bgp -> serviceArguments.bgp is True, mode honours nat_mode."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            nat_mode="FULLNAT",
            vip_mode="bgp",
        )
        self.assertIs(result["serviceArguments"]["bgp"], True)
        # bgp honours nat_mode (NOT forced onearm).
        self.assertEqual(result["serviceArguments"]["mode"], 2)

    def test_l2_aap_vip_mode_sets_service_bgp_false(self):
        """vip_mode=l2_aap -> serviceArguments.bgp is False AND mode == 1 (onearm)."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            vip_mode="l2_aap",
        )
        self.assertIs(result["serviceArguments"]["bgp"], False)
        self.assertEqual(result["serviceArguments"]["mode"], 1)

    def test_no_vip_mode_sets_service_bgp_false(self):
        """vip_mode=None (default/no-flavor) -> serviceArguments.bgp is False."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
        )
        self.assertIs(result["serviceArguments"]["bgp"], False)

    def test_no_vip_mode_preserves_prior_nat_mode_behavior(self):
        """vip_mode=None (unspecified) preserves the prior nat_mode-only behavior."""
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "TCP", "protocol_port": 80},
            nat_mode="FULLNAT",
        )
        self.assertEqual(result["serviceArguments"]["mode"], 2)


class TestHmProbeRetriesFromMaxRetriesDown(unittest.TestCase):
    """UPTAKE-02 (D-05): the translator service-level probe_retries must derive
    from Octavia max_retries_down (the down-count == LoxiLB inActTryThr), NOT
    max_retries (the up-count). Both LoxiLB knobs (service probeRetries +
    per-endpoint inactiveReTries) feed the same inActTryThr counter.
    """

    def _hm(self, **overrides):
        from octavia_loxilb_driver.schema.octavia_intent.health_monitor import (
            HealthMonitor,
        )

        defaults = dict(
            id="hm-1",
            project_id="p1",
            pool_id="pool-1",
            type="TCP",
            delay=5,
            timeout=3,
            max_retries=5,
            max_retries_down=3,
        )
        defaults.update(overrides)
        return HealthMonitor(**defaults)

    def test_probe_retries_from_max_retries_down(self):
        """_hm_to_probe_kwargs emits probe_retries == max_retries_down (3), not 5."""
        from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
            _hm_to_probe_kwargs,
        )

        hm = self._hm(max_retries=5, max_retries_down=3)
        kwargs = _hm_to_probe_kwargs(hm, member_port=80)
        self.assertEqual(kwargs["probe_retries"], 3)
        self.assertNotEqual(kwargs["probe_retries"], 5)

    def test_probe_retries_distinct_from_max_retries(self):
        """A different max_retries must not leak into probe_retries."""
        from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
            _hm_to_probe_kwargs,
        )

        hm = self._hm(max_retries=9, max_retries_down=2)
        kwargs = _hm_to_probe_kwargs(hm, member_port=80)
        self.assertEqual(kwargs["probe_retries"], 2)

    def test_both_probe_paths_agree_on_max_retries_down(self):
        """Two-path agreement (D-05 / T-08-04): for the SAME HM, the translator
        service-level probe_retries and the HM sub-driver per-endpoint
        inactiveReTries derive from the SAME field (max_retries_down)."""
        from unittest import mock as _mock

        from octavia_loxilb_driver.driver import healthmonitor_driver
        from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
            _hm_to_probe_kwargs,
        )

        # Translator (Pydantic intent) service-level probe_retries.
        hm_intent = self._hm(max_retries=7, max_retries_down=4)
        svc_retries = _hm_to_probe_kwargs(hm_intent, member_port=80)[
            "probe_retries"
        ]

        # HM sub-driver per-endpoint inactiveReTries for the same logical HM.
        driver = healthmonitor_driver.HealthMonitorDriver(
            _mock.MagicMock(), _mock.MagicMock(), _mock.MagicMock()
        )
        hm_dict = {
            "type": "TCP",
            "delay": 5,
            "timeout": 3,
            "max_retries": 7,
            "max_retries_down": 4,
        }
        member = {"address": "10.0.0.10", "protocol_port": 80}
        ep_retries = driver._build_endpoint_config(
            hm_dict, member, service_proto="tcp"
        )["inactiveReTries"]

        self.assertEqual(svc_retries, 4)
        self.assertEqual(ep_retries, 4)
        self.assertEqual(svc_retries, ep_retries)


class TestWeightedRoundRobinSel(unittest.TestCase):
    """UPTAKE-03 (D-03): ROUND_ROBIN + non-uniform enabled member weights must
    emit LoxiLB sel=2 (LbSelPrio / weighted-RR) on BOTH translator paths.

    Proven from upstream loxilb: rr (sel=0) IGNORES weights
    (loxilb-io/loxilb-ebpf -> kernel/llb_kern_natlbfwd.c); weight expansion
    happens ONLY for LbSelPrio (loxilb-io/loxilb -> pkg/loxinet/rules.go).
    Uniform-weight RR stays sel=0 (cheaper datapath).
    """

    # ---------------------------------------------- dict-native path (live)

    def _rr_pool(self, members):
        return {"lb_algorithm": "ROUND_ROBIN", "members": members}

    def test_dict_rr_uniform_weights_stays_sel_0(self):
        """dict-native: ROUND_ROBIN + all weight==1 -> sel == 0."""
        pool = self._rr_pool(
            [
                {"address": "10.0.1.1", "protocol_port": 80, "weight": 1},
                {"address": "10.0.1.2", "protocol_port": 80, "weight": 1},
            ]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["serviceArguments"]["sel"], 0)

    def test_dict_rr_non_uniform_weights_becomes_sel_2(self):
        """dict-native: ROUND_ROBIN + weights 1 and 3 -> sel == 2 (LbSelPrio)."""
        pool = self._rr_pool(
            [
                {"address": "10.0.1.1", "protocol_port": 80, "weight": 1},
                {"address": "10.0.1.2", "protocol_port": 80, "weight": 3},
            ]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["serviceArguments"]["sel"], 2)

    def test_dict_rr_uniformity_over_enabled_members_only(self):
        """dict-native: a DISABLED non-uniform member is ignored; enabled members
        are uniform -> sel stays 0 (T-08-03: disabled outlier cannot force WRR)."""
        pool = self._rr_pool(
            [
                {"address": "10.0.1.1", "protocol_port": 80, "weight": 1},
                {"address": "10.0.1.2", "protocol_port": 80, "weight": 1},
                {
                    "address": "10.0.1.3",
                    "protocol_port": 80,
                    "weight": 9,
                    "enabled": False,
                },
            ]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["serviceArguments"]["sel"], 0)

    def test_dict_rr_single_member_stays_sel_0(self):
        """dict-native: a single-member RR pool is trivially uniform -> sel 0."""
        pool = self._rr_pool(
            [{"address": "10.0.1.1", "protocol_port": 80, "weight": 5}]
        )
        result = lb_to_loxilb_service_from_dict(
            {"id": "lb-1", "vip_address": "10.0.0.1"},
            {"protocol": "HTTP", "protocol_port": 80},
            pool=pool,
        )
        self.assertEqual(result["serviceArguments"]["sel"], 0)

    def test_dict_other_algorithms_unaffected(self):
        """dict-native: LEAST_CONNECTIONS/SOURCE_IP/SOURCE_IP_PORT mappings are
        regression-locked regardless of weights."""
        cases = {"LEAST_CONNECTIONS": 4, "SOURCE_IP": 3, "SOURCE_IP_PORT": 1}
        for algo, expected_sel in cases.items():
            pool = {
                "lb_algorithm": algo,
                "members": [
                    {"address": "10.0.1.1", "protocol_port": 80, "weight": 1},
                    {"address": "10.0.1.2", "protocol_port": 80, "weight": 3},
                ],
            }
            result = lb_to_loxilb_service_from_dict(
                {"id": "lb-1", "vip_address": "10.0.0.1"},
                {"protocol": "HTTP", "protocol_port": 80},
                pool=pool,
            )
            self.assertEqual(
                result["serviceArguments"]["sel"], expected_sel, msg=algo
            )

    # ----------------------------------------------------- Pydantic path

    def _pydantic_lb(self, algorithm, weights, admin_states=None):
        """Build a gated LoadBalancer intent with one listener/pool and members
        carrying the given weights (and optional admin_state_up flags)."""
        if admin_states is None:
            admin_states = [True] * len(weights)
        members = [
            Member(
                id=f"m{i}",
                project_id="p1",
                pool_id="pool-1",
                address=f"10.0.1.{i + 1}",
                protocol_port=80,
                weight=w,
                admin_state_up=admin_states[i],
            )
            for i, w in enumerate(weights)
        ]
        pool = Pool(
            id="pool-1",
            project_id="p1",
            protocol="TCP",
            lb_algorithm=algorithm,
            members=members,
        )
        listener = Listener(
            id="l1",
            project_id="p1",
            protocol="TCP",
            protocol_port=80,
            default_pool=pool,
        )
        return LoadBalancer(
            id="lb-1",
            project_id="p1",
            vip_address="10.0.0.1",
            listeners=[listener],
        )

    def test_pydantic_rr_uniform_weights_stays_sel_0(self):
        """Pydantic: ROUND_ROBIN + uniform weights -> sel VALUE_0 (int 0)."""
        intent = self._pydantic_lb("ROUND_ROBIN", [1, 1])
        entry = lb_to_loxilb_service(intent)
        self.assertEqual(int(entry.service_arguments.sel), 0)

    def test_pydantic_rr_non_uniform_weights_becomes_sel_2(self):
        """Pydantic: ROUND_ROBIN + non-uniform weights -> sel VALUE_2 (int 2)."""
        intent = self._pydantic_lb("ROUND_ROBIN", [1, 3])
        entry = lb_to_loxilb_service(intent)
        self.assertEqual(int(entry.service_arguments.sel), 2)

    def test_pydantic_rr_uniformity_over_enabled_members_only(self):
        """Pydantic: a disabled non-uniform member is ignored -> sel stays 0."""
        intent = self._pydantic_lb(
            "ROUND_ROBIN", [1, 1, 9], admin_states=[True, True, False]
        )
        entry = lb_to_loxilb_service(intent)
        self.assertEqual(int(entry.service_arguments.sel), 0)

    def test_pydantic_other_algorithms_unaffected(self):
        """Pydantic: non-RR algorithms keep their mapping regardless of weight."""
        cases = {"LEAST_CONNECTIONS": 4, "SOURCE_IP": 3, "SOURCE_IP_PORT": 1}
        for algo, expected_sel in cases.items():
            intent = self._pydantic_lb(algo, [1, 3])
            entry = lb_to_loxilb_service(intent)
            self.assertEqual(
                int(entry.service_arguments.sel), expected_sel, msg=algo
            )


if __name__ == "__main__":
    unittest.main()
