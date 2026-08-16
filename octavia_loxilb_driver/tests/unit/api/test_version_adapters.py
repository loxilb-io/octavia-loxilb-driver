"""Unit tests for LoxiLB version discovery + per-version adapter routing.

Covers MATRIX-01 (Plan 06-01):
  - get_loxilb_version() probes the real GET /version endpoint (written from scratch).
  - get_version_adapter() factory routes known version keys to distinct adapters
    and raises octavia-lib UnsupportedOptionError for unknown keys.
  - LoxiLBAPIClient selects the adapter on connect (auto-discover or api_version
    override) and fails closed on an unsupported version.

All tests are local — no AWS, no live LoxiLB. The session GET is mocked.
"""

from unittest import mock

import octavia_lib.api.drivers.exceptions as driver_exceptions
from oslo_config import cfg

from octavia_loxilb_driver.api.loxilb_client import LoxiLBAPIClient
from octavia_loxilb_driver.common import constants
from octavia_loxilb_driver.tests.unit import base

CONF = cfg.CONF


class TestGetLoxiLBVersion(base.TestCase):
    """Task 1: get_loxilb_version() hits /version and parses the response."""

    def setUp(self):
        super().setUp()
        self.session_mock = mock.MagicMock()
        self.session_patch = mock.patch(
            "requests.Session", return_value=self.session_mock
        )
        self.session_patch.start()
        self.client = LoxiLBAPIClient()

    def _mock_get_response(self, status_code, payload=None):
        resp = mock.MagicMock()
        resp.status_code = status_code
        resp.content = b"{}" if payload is None else b"non-empty"
        resp.json.return_value = payload or {}
        resp.text = ""
        return resp

    def test_version_path_is_the_real_version_endpoint(self):
        """LOXILB_VERSION_PATH points at the real /version swagger endpoint."""
        self.assertTrue(constants.LOXILB_VERSION_PATH.endswith("/version"))
        self.assertNotIn("config/version", constants.LOXILB_VERSION_PATH)

    def test_get_loxilb_version_returns_version_string(self):
        """On a recorded /version payload, returns the parsed version string."""
        self.session_mock.request.return_value = self._mock_get_response(
            200, {"version": "v6.0", "buildInfo": "build-123"}
        )

        version = self.client.get_loxilb_version()

        self.assertEqual("v6.0", version)
        # Assert it hit the /version path (mocked) — inspect the request call.
        called_path = self.session_mock.request.call_args[0][1]
        self.assertTrue(called_path.endswith(constants.LOXILB_VERSION_PATH))
        self.assertNotIn("config/version", called_path)

    def test_get_loxilb_version_returns_none_on_404(self):
        """On 404/unreachable, returns None so the caller can fall back."""
        self.session_mock.request.return_value = self._mock_get_response(404)
        self.assertIsNone(self.client.get_loxilb_version())

    def test_get_loxilb_version_returns_none_on_connection_error(self):
        """A transport failure returns None (older builds without /version)."""
        import requests

        self.session_mock.request.side_effect = requests.exceptions.ConnectionError(
            "refused"
        )
        self.assertIsNone(self.client.get_loxilb_version())


class TestApiVersionOpt(base.TestCase):
    """Task 1: [loxilb] api_version opt exists and defaults to None."""

    def test_api_version_opt_present_and_defaults_none(self):
        self.assertIsNone(CONF.loxilb.api_version)

    def test_supported_versions_allowlist_present(self):
        self.assertIsInstance(constants.SUPPORTED_LOXILB_VERSIONS, dict)
        self.assertGreaterEqual(len(constants.SUPPORTED_LOXILB_VERSIONS), 2)
        self.assertTrue(hasattr(constants, "LOXILB_PRIMARY_VERSION"))


class TestVersionAllowlist(base.TestCase):
    """Phase 14.6 Plan 05 Task 1 (SWAP-06): the allowlist carries REAL strings.

    Before this plan, SUPPORTED_LOXILB_VERSIONS was {"v6.0", "v5.9"} — strings
    no build has ever reported — so a public LoxiLB was refused at connect time
    unless the operator pinned [loxilb] api_version. That is the D-09 defect.
    """

    def test_primary_version_is_an_allowlist_key(self):
        """LOXILB_PRIMARY_VERSION MUST be a key of SUPPORTED_LOXILB_VERSIONS.

        LoxiLBAPIClient._select_adapter_by_endpoint_probe() reads it with a bare
        [] subscript:

            primary_key = constants.SUPPORTED_LOXILB_VERSIONS[
                constants.LOXILB_PRIMARY_VERSION
            ]

        so a non-key raises a raw KeyError — an unhandled crash, NOT the
        designed fail-closed UnsupportedOptionError. That would silently violate
        the invariant version_adapters.py states in its module docstring. This
        assertion is the guard; no other test covers the path with a mutated
        constant.
        """
        self.assertIn(
            constants.LOXILB_PRIMARY_VERSION, constants.SUPPORTED_LOXILB_VERSIONS
        )
        # And it must resolve to a real, registered adapter.
        from octavia_loxilb_driver.api import version_adapters

        key = constants.SUPPORTED_LOXILB_VERSIONS[constants.LOXILB_PRIMARY_VERSION]
        self.assertIsInstance(
            version_adapters.get_version_adapter(key),
            version_adapters.BaseVersionAdapter,
        )

    def test_oss_version_string_has_no_v_prefix(self):
        """The runtime string is "0.9.8.8", NOT "v0.9.8.8".

        Upstream's Makefile strips the leading v deliberately
        (`override VERSION:=$(patsubst v%,%,$(VERSION))`), and the lookup in
        _select_version_adapter is an exact, unnormalized dict-key match on the
        raw JSON `version` field — no strip, no lstrip("v"), no semver compare.
        A "v0.9.8.8" key would therefore fail closed exactly as the D-09 bug
        did, and the failure would look identical. This is the single
        highest-consequence regression guard in the plan.

        The GIT TAG (.loxilb-version) does carry the "v" — different record,
        different shape, deliberately not conflated.
        """
        self.assertIn("0.9.8.8", constants.SUPPORTED_LOXILB_VERSIONS)
        self.assertNotIn("v0.9.8.8", constants.SUPPORTED_LOXILB_VERSIONS)
        self.assertEqual("0.9.8.8", constants.LOXILB_OSS_VERSION)
        self.assertFalse(constants.LOXILB_OSS_VERSION.startswith("v"))
        for version_string, key in constants.SUPPORTED_LOXILB_VERSIONS.items():
            if key == constants.LOXILB_VERSION_KEY_OSS:
                self.assertFalse(
                    version_string.startswith("v"),
                    msg=f"OSS discovery key {version_string!r} must not carry a 'v'",
                )

    def test_public_oss_strings_map_to_the_oss_key(self):
        """All three real public build strings resolve to one internal key."""
        for version_string in ("0.9.8.8", "0.9.8.6-beta", "0.9.8-dev"):
            self.assertEqual(
                constants.LOXILB_VERSION_KEY_OSS,
                constants.SUPPORTED_LOXILB_VERSIONS.get(version_string),
                msg=f"{version_string} must resolve to the OSS adapter key",
            )

    def test_pin_only_sentinels_are_preserved(self):
        """v6.0/v5.9 stay as the [loxilb] api_version escape hatch.

        Three cicd/octavia-aws-testbed/deploy-loxilb-*.sh scripts write
        `api_version = v6.0` against the internal enterprise build. SWAP-06
        makes those pins redundant for public builds; it must not break them.
        """
        self.assertEqual(
            constants.LOXILB_VERSION_KEY_PRIMARY,
            constants.SUPPORTED_LOXILB_VERSIONS.get("v6.0"),
        )
        self.assertEqual(
            constants.LOXILB_VERSION_KEY_SECOND,
            constants.SUPPORTED_LOXILB_VERSIONS.get("v5.9"),
        )
        # The internal keys themselves are asserted against version-tags.yaml by
        # tests/contract — they must not drift.
        self.assertEqual("v6.0", constants.LOXILB_VERSION_KEY_PRIMARY)
        self.assertEqual("v5.9", constants.LOXILB_VERSION_KEY_SECOND)


class TestVersionAdapterFactory(base.TestCase):
    """Task 2: get_version_adapter() routes keys to distinct adapters."""

    def setUp(self):
        super().setUp()
        from octavia_loxilb_driver.api import version_adapters

        self.version_adapters = version_adapters
        # Address the keys by NAME, never by position in .values(): since
        # Phase 14.6 three separate public version strings share the single
        # "oss" key, so values()[0] and values()[1] are BOTH "oss".
        self.primary_key = constants.LOXILB_VERSION_KEY_PRIMARY
        self.second_key = constants.LOXILB_VERSION_KEY_SECOND

    def test_primary_and_second_keys_return_distinct_adapters(self):
        primary = self.version_adapters.get_version_adapter(self.primary_key)
        second = self.version_adapters.get_version_adapter(self.second_key)
        self.assertIsNot(type(primary), type(second))

    def test_adapters_share_method_surface(self):
        primary = self.version_adapters.get_version_adapter(self.primary_key)
        second = self.version_adapters.get_version_adapter(self.second_key)
        self.assertIsInstance(primary, self.version_adapters.BaseVersionAdapter)
        self.assertIsInstance(second, self.version_adapters.BaseVersionAdapter)

    def test_unknown_key_raises_octavia_lib_unsupported_option(self):
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            self.version_adapters.get_version_adapter("v0.0-bogus")


class TestClientVersionSelection(base.TestCase):
    """Task 3: connect-time discovery + api_version override on the client."""

    def setUp(self):
        super().setUp()
        self.session_mock = mock.MagicMock()
        self.session_patch = mock.patch(
            "requests.Session", return_value=self.session_mock
        )
        self.session_patch.start()
        from octavia_loxilb_driver.api import version_adapters

        self.version_adapters = version_adapters
        # Address the keys by NAME, never by position in .values() — three
        # public version strings now share the single "oss" key (Phase 14.6).
        self.primary_key = constants.LOXILB_VERSION_KEY_PRIMARY
        self.second_key = constants.LOXILB_VERSION_KEY_SECOND
        self.oss_key = constants.LOXILB_VERSION_KEY_OSS
        # version string that maps to the second key
        self.second_version_string = next(
            v
            for v, k in constants.SUPPORTED_LOXILB_VERSIONS.items()
            if k == self.second_key
        )
        self.primary_version_string = next(
            v
            for v, k in constants.SUPPORTED_LOXILB_VERSIONS.items()
            if k == self.primary_key
        )
        self.oss_version_strings = sorted(
            v
            for v, k in constants.SUPPORTED_LOXILB_VERSIONS.items()
            if k == self.oss_key
        )

    def _mock_version_response(self, version_string):
        resp = mock.MagicMock()
        resp.status_code = 200
        resp.content = b"non-empty"
        resp.json.return_value = {"version": version_string, "buildInfo": "b"}
        resp.text = ""
        return resp

    def _mock_404(self):
        resp = mock.MagicMock()
        resp.status_code = 404
        resp.content = b""
        resp.json.return_value = {}
        resp.text = ""
        return resp

    def test_autodiscovery_selects_primary_adapter(self):
        self.session_mock.request.return_value = self._mock_version_response(
            self.primary_version_string
        )
        client = LoxiLBAPIClient()
        primary_type = type(
            self.version_adapters.get_version_adapter(self.primary_key)
        )
        self.assertIsInstance(client.version_adapter, primary_type)

    def test_api_version_override_selects_second_without_discovery(self):
        CONF.set_override("api_version", self.second_key, group="loxilb")
        self.addCleanup(CONF.clear_override, "api_version", group="loxilb")
        client = LoxiLBAPIClient()
        second_type = type(
            self.version_adapters.get_version_adapter(self.second_key)
        )
        self.assertIsInstance(client.version_adapter, second_type)
        # Override path must not call discovery (no /version GET).
        for call in self.session_mock.request.call_args_list:
            self.assertNotIn("/version", call[0][1])

    def test_unknown_discovered_version_fails_closed(self):
        self.session_mock.request.return_value = self._mock_version_response(
            "v0.0-bogus"
        )
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            LoxiLBAPIClient()

    def test_unknown_pinned_api_version_fails_closed(self):
        CONF.set_override("api_version", "v0.0-bogus", group="loxilb")
        self.addCleanup(CONF.clear_override, "api_version", group="loxilb")
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            LoxiLBAPIClient()

    def test_public_oss_version_strings_resolve_without_a_pin(self):
        """SWAP-06 acceptance: a real public build connects with NO api_version pin.

        This is the D-09 defect closed. Every literal string a public
        loxilb-io/loxilb build reports at GET /netlox/v1/version must resolve to
        OSSVersionAdapter with [loxilb] api_version unset — publishing a driver
        that refuses the published LoxiLB is the outcome this prevents.
        """
        self.assertIsNone(CONF.loxilb.api_version, "no pin must be active")
        self.assertEqual(
            ["0.9.8-dev", "0.9.8.6-beta", "0.9.8.8"], self.oss_version_strings
        )

        for version_string in self.oss_version_strings:
            self.session_mock.request.return_value = self._mock_version_response(
                version_string
            )
            client = LoxiLBAPIClient()
            self.assertIsInstance(
                client.version_adapter,
                self.version_adapters.OSSVersionAdapter,
                msg=f"{version_string} must resolve to the OSS adapter with no pin",
            )
            # The narrow public surface, not the enterprise one.
            self.assertTrue(client.version_adapter.supports_algorithm(6))
            self.assertFalse(client.version_adapter.supports_algorithm(7))
            self.assertFalse(client.version_adapter.supports_nat_mode(6))

    def test_unknown_version_still_fails_closed(self):
        """The fail-closed invariant survives the fix.

        Widening the allowlist must not turn an unrecognised build into a
        silent default — version_adapters' stated invariant is "fails closed,
        never silent".
        """
        self.session_mock.request.return_value = self._mock_version_response(
            "9.9.9-nonesuch"
        )
        with self.assertRaises(driver_exceptions.UnsupportedOptionError):
            LoxiLBAPIClient()

    def test_version_unreachable_falls_back_to_endpoint_probe(self):
        # /version 404 -> get_loxilb_version() returns None -> endpoint-presence probe.
        self.session_mock.request.return_value = self._mock_404()
        client = LoxiLBAPIClient()
        # Never silently leaves version_adapter unset...
        self.assertIsNotNone(client.version_adapter)
        # ...and since Phase 14.6 the fallback resolves to the NARROW public
        # adapter, not the wide enterprise one. An old build with no /version is
        # gated more tightly, never more loosely — the conservative direction.
        self.assertIsInstance(
            client.version_adapter, self.version_adapters.OSSVersionAdapter
        )
        self.assertFalse(client.version_adapter.supports_algorithm(10))
        self.assertFalse(client.version_adapter.supports_nat_mode(6))


class TestSupportsGap(base.TestCase):
    """Plan 08-01 Task 2 (D-02): per-version supported_gaps + supports_gap predicate.

    The predicate mirrors the existing supported_algorithms/supports_algorithm
    shape exactly (a fail-closed set-membership check). v6.0 (PrimaryVersionAdapter)
    declares only the gaps actually present in the pinned vendored swagger
    (get-by-tuple + endpoint op); native-id/PATCH/per-resource-status and the 5
    in-progress phase-73 gaps are ABSENT and must return False.
    """

    def setUp(self):
        super().setUp()
        from octavia_loxilb_driver.api import version_adapters

        self.version_adapters = version_adapters

    def test_base_adapter_supports_gap_is_fail_closed(self):
        """BaseVersionAdapter default supported_gaps is empty -> always False.

        This is the T-08-01 fail-closed substrate: an unknown/absent gap returns
        False so downstream code raises UnsupportedOptionError, never silently
        accepts a field the version cannot honor.
        """
        base_adapter = self.version_adapters.BaseVersionAdapter()
        self.assertEqual(set(), base_adapter.supported_gaps)
        self.assertFalse(base_adapter.supports_gap("GAP-LX-999"))
        self.assertFalse(base_adapter.supports_gap("GAP-LX-001"))

    def test_primary_v60_supports_present_gaps(self):
        """v6.0 ships get-by-tuple (GAP-LX-002) + endpoint op (GAP-LX-015)."""
        primary = self.version_adapters.PrimaryVersionAdapter()
        self.assertTrue(primary.supports_gap("GAP-LX-002"))
        self.assertTrue(primary.supports_gap("GAP-LX-015"))

    def test_primary_v60_rejects_absent_merged_gaps(self):
        """native-id/status/PATCH/admin-toggle are ABSENT in the pinned v6.0 swagger."""
        primary = self.version_adapters.PrimaryVersionAdapter()
        self.assertFalse(primary.supports_gap("GAP-LX-001"))  # native opaque id
        self.assertFalse(primary.supports_gap("GAP-LX-004"))  # per-resource status
        self.assertFalse(primary.supports_gap("GAP-LX-022"))  # admin_state toggle
        self.assertFalse(primary.supports_gap("GAP-LX-023"))  # in-place PATCH

    def test_primary_v60_rejects_all_in_progress_gaps(self):
        """The 5 in-progress phase-73 gaps are not advertised by v6.0 (fail-closed)."""
        primary = self.version_adapters.PrimaryVersionAdapter()
        for gap_id in (
            "GAP-LX-020",
            "GAP-LX-003",
            "GAP-LX-025",
            "GAP-LX-012",
            "GAP-LX-013",
        ):
            self.assertFalse(
                primary.supports_gap(gap_id),
                msg=f"{gap_id} must be fail-closed False on v6.0",
            )

    def test_second_v59_supports_gap_present(self):
        """The second adapter inherits the predicate (set membership)."""
        second = self.version_adapters.SecondVersionAdapter()
        # predicate exists + is fail-closed for an absent gap on the second version
        self.assertFalse(second.supports_gap("GAP-LX-001"))

    def test_resolved_adapter_exposes_supports_gap(self):
        """A get_version_adapter-resolved adapter exposes the predicate."""
        adapter = self.version_adapters.get_version_adapter(
            constants.LOXILB_VERSION_KEY_PRIMARY
        )
        self.assertTrue(hasattr(adapter, "supports_gap"))
        self.assertTrue(callable(adapter.supports_gap))
        # primary key -> v6.0 advertised gap is True, absent gap is False
        self.assertTrue(adapter.supports_gap("GAP-LX-002"))
        self.assertFalse(adapter.supports_gap("GAP-LX-001"))


class TestOSSVersionAdapter(base.TestCase):
    """Phase 14.6 Plan 05 Task 2 (SWAP-06): the PUBLIC loxilb-io/loxilb adapter.

    OSSVersionAdapter's capability sets are derived from the vendored PUBLIC
    swagger (3rdparty/loxilb/api/swagger.yml, definitions key
    LoadbalanceEntry.serviceArguments) as regenerated by SWAP-05:
    LoadbalanceEntryServiceArgumentsSel stops at VALUE_6 and ...Mode at
    VALUE_5. The enterprise-only sel 7-10 / mode 6 must be gated OFF here, and
    must simultaneously stay ON for the pin-only enterprise adapters.
    """

    def setUp(self):
        super().setUp()
        from octavia_loxilb_driver.api import version_adapters

        self.version_adapters = version_adapters

    def test_oss_adapter_is_registered_and_keyed_on_the_oss_constant(self):
        adapter = self.version_adapters.get_version_adapter(
            constants.LOXILB_VERSION_KEY_OSS
        )
        self.assertIsInstance(adapter, self.version_adapters.OSSVersionAdapter)
        self.assertIsInstance(adapter, self.version_adapters.BaseVersionAdapter)
        self.assertEqual(constants.LOXILB_VERSION_KEY_OSS, adapter.version_key)

    def test_oss_adapter_surface(self):
        """sel 0-6 accepted; the enterprise-only sel 7-10 fail closed.

        mode 0-5 accepted (fullproxy=4 and hostonearm=5 ARE public); the
        enterprise-only aigw mode=6 fails closed.
        """
        oss = self.version_adapters.OSSVersionAdapter()

        for sel in range(0, 7):
            self.assertTrue(
                oss.supports_algorithm(sel),
                msg=f"public swagger defines sel={sel} (VALUE_{sel})",
            )
        for sel in (7, 8, 9, 10):
            self.assertFalse(
                oss.supports_algorithm(sel),
                msg=f"sel={sel} is enterprise-only and must be gated off",
            )

        for mode in range(0, 6):
            self.assertTrue(
                oss.supports_nat_mode(mode),
                msg=f"public swagger defines mode={mode} (VALUE_{mode})",
            )
        self.assertFalse(
            oss.supports_nat_mode(6), msg="mode=6 (aigw) is enterprise-only"
        )

        self.assertEqual({0, 1, 2, 3, 4, 5, 6}, oss.supported_algorithms)
        self.assertEqual({0, 1, 2, 3, 4, 5}, oss.supported_nat_modes)

    def test_oss_adapter_gaps(self):
        """supported_gaps is justified against the committed public swagger.

        Present: endpoint `oper` (GAP-LX-015, swagger LoadbalanceEntry.
        serviceArguments.oper enum [0,1,2]) and the get-by-tuple
        DELETE/GET loadbalancer paths (GAP-LX-002). Absent -> fail-closed off:
        native opaque id, per-resource status, in-place PATCH, admin_state
        toggle, and the 5 phase-73 gaps.
        """
        oss = self.version_adapters.OSSVersionAdapter()

        self.assertTrue(oss.supports_gap("GAP-LX-002"))
        self.assertTrue(oss.supports_gap("GAP-LX-015"))
        self.assertEqual({"GAP-LX-002", "GAP-LX-015"}, oss.supported_gaps)

        for gap_id in (
            "GAP-LX-001",  # native opaque id
            "GAP-LX-004",  # per-resource status
            "GAP-LX-022",  # admin_state toggle
            "GAP-LX-023",  # in-place PATCH
            "GAP-LX-020",
            "GAP-LX-003",
            "GAP-LX-025",
            "GAP-LX-012",
            "GAP-LX-013",
        ):
            self.assertFalse(
                oss.supports_gap(gap_id),
                msg=f"{gap_id} is absent from the public swagger -> fail-closed",
            )

    def test_enterprise_adapters_keep_their_wide_surface(self):
        """Anti-regression: SWAP-05 must NOT have narrowed the pin-only adapters.

        The enterprise build genuinely accepts sel 7-10 / mode 6 and is pinned
        explicitly by cicd/octavia-aws-testbed/deploy-loxilb-*.sh via
        `[loxilb] api_version = v6.0`. Narrowing these to the public surface
        would make the driver reject valid enterprise features on the internal
        testbed — a real regression, not a cleanup.
        """
        primary = self.version_adapters.PrimaryVersionAdapter()
        self.assertTrue(primary.supports_algorithm(10))  # wrr-hash
        self.assertTrue(primary.supports_nat_mode(6))  # aigw
        self.assertEqual(
            {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10}, primary.supported_algorithms
        )
        self.assertEqual({0, 1, 2, 3, 4, 5, 6}, primary.supported_nat_modes)

        second = self.version_adapters.SecondVersionAdapter()
        self.assertTrue(second.supports_algorithm(9))
        self.assertEqual({0, 1, 2, 3, 4, 5, 6, 7, 8, 9}, second.supported_algorithms)
        self.assertEqual({0, 1, 2, 3, 5}, second.supported_nat_modes)

    def test_the_three_adapters_are_distinct_classes(self):
        oss = self.version_adapters.get_version_adapter(
            constants.LOXILB_VERSION_KEY_OSS
        )
        primary = self.version_adapters.get_version_adapter(
            constants.LOXILB_VERSION_KEY_PRIMARY
        )
        second = self.version_adapters.get_version_adapter(
            constants.LOXILB_VERSION_KEY_SECOND
        )
        self.assertEqual(3, len({type(oss), type(primary), type(second)}))
