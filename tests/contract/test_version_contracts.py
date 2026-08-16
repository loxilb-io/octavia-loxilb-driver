"""Offline LoxiLB version contract tests (MATRIX-02 / D-08).

These tests drive the Plan 06-01 adapter factory
(``octavia_loxilb_driver.api.version_adapters.get_version_adapter``) from
recorded ``GET /version`` fixtures for ALL THREE supported LoxiLB builds,
asserting each maps to the correct per-version adapter and exposes the expected
API-surface delta — with NO live LoxiLB stack and zero c5.metal cost.

Per D-01 only the primary version runs live; the second version is validated
EXCLUSIVELY here, so this is the authoritative offline gate for it.

Phase 14.6 (SWAP-06) added the OSS case: ``fixtures/OSS/capability.json`` is a
genuinely recorded body from a public ``loxilb-io/loxilb`` v0.9.8.8 build, and
``test_public_oss_version_string_maps_without_a_pin`` is the offline proof that
the shipped driver accepts the published LoxiLB with no ``[loxilb] api_version``
pin. PRIMARY/SECOND remain D-06 placeholders describing the enterprise build.

Parse step note (06-01 reconciliation): Plan 06-02's <interfaces> block lists a
``parse_capability_response`` helper as a 06-01 export, but 06-01 implemented
version parsing inside ``LoxiLBAPIClient.get_loxilb_version()`` (see
06-01-SUMMARY) rather than as a standalone function on version_adapters. This
module therefore replicates that exact, documented parse contract locally
(``_parse_capability_response``): read the swagger ``VersionGetEntry.version``
field and map it through ``constants.SUPPORTED_LOXILB_VERSIONS`` (the T-06-01
allowlist), raising octavia-lib ``UnsupportedOptionError`` on an
unknown/malformed payload — then feed the resulting key to the real factory.
"""

import json
import os

import octavia_lib.api.drivers.exceptions as driver_exceptions
import pytest
import yaml

from octavia_loxilb_driver.api import version_adapters
from octavia_loxilb_driver.common import constants

pytestmark = pytest.mark.contract

_CONTRACT_DIR = os.path.dirname(os.path.abspath(__file__))
_FIXTURES_DIR = os.path.join(_CONTRACT_DIR, "fixtures")
_VERSION_TAGS = os.path.join(_CONTRACT_DIR, "version-tags.yaml")


def _parse_capability_response(payload):
    """Map a recorded GET /version payload to an internal version key.

    Mirrors the 06-01 ``get_loxilb_version()`` + allowlist-mapping contract:
    read the ``version`` field of the swagger ``VersionGetEntry`` and resolve it
    through ``constants.SUPPORTED_LOXILB_VERSIONS`` (T-06-01 allowlist). The raw
    response is untrusted — anything not on the allowlist fails closed via
    octavia-lib ``UnsupportedOptionError`` (D-07 "not silent").
    """
    version_string = None
    if isinstance(payload, dict):
        version_string = payload.get("version")

    version_key = None
    if isinstance(version_string, str):
        version_key = constants.SUPPORTED_LOXILB_VERSIONS.get(version_string)

    if version_key is None:
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                f"Unsupported/malformed LoxiLB /version payload: "
                f"version={version_string!r}."
            ),
            operator_fault_string=(
                "MATRIX-02/T-06-01: recorded /version payload did not map to "
                f"any key in SUPPORTED_LOXILB_VERSIONS "
                f"({sorted(constants.SUPPORTED_LOXILB_VERSIONS)})."
            ),
        )
    return version_key


def _load_fixture(version_dir):
    path = os.path.join(_FIXTURES_DIR, version_dir, "capability.json")
    with open(path) as fh:
        return json.load(fh)


def _load_version_tags():
    with open(_VERSION_TAGS) as fh:
        return yaml.safe_load(fh)


# (fixture_dir, expected internal version key, expected adapter class)
_VERSION_CASES = [
    pytest.param(
        "OSS",
        constants.LOXILB_VERSION_KEY_OSS,
        version_adapters.OSSVersionAdapter,
        id="oss",
    ),
    pytest.param(
        "PRIMARY",
        constants.LOXILB_VERSION_KEY_PRIMARY,
        version_adapters.PrimaryVersionAdapter,
        id="primary",
    ),
    pytest.param(
        "SECOND",
        constants.LOXILB_VERSION_KEY_SECOND,
        version_adapters.SecondVersionAdapter,
        id="second",
    ),
]


@pytest.mark.parametrize("fixture_dir,expected_key,expected_cls", _VERSION_CASES)
def test_fixture_maps_to_expected_adapter(fixture_dir, expected_key, expected_cls):
    """Each recorded version fixture drives the factory to its adapter type.

    The SECOND case is the offline-only proof that the second LoxiLB version
    routes correctly without a live stack.
    """
    payload = _load_fixture(fixture_dir)

    version_key = _parse_capability_response(payload)
    assert version_key == expected_key

    adapter = version_adapters.get_version_adapter(version_key)
    assert isinstance(adapter, expected_cls)
    assert isinstance(adapter, version_adapters.BaseVersionAdapter)


@pytest.mark.parametrize("fixture_dir,expected_key,expected_cls", _VERSION_CASES)
def test_adapter_exposes_expected_api_surface(fixture_dir, expected_key, expected_cls):
    """Per-version adapters expose the genuine LoadbalanceEntry.serviceArguments
    sel/mode delta.

    Three-way, explicit expectation — deliberately NOT an if/else, so a newly
    added case cannot be swept silently into another version's branch:

      * PRIMARY (enterprise, pin-only): the widest surface — sel=10 wrr-hash,
        mode=4 fullproxy, mode=6 aigw.
      * SECOND (enterprise, pin-only): predates those additions -> all False.
      * OSS (public, Phase 14.6): sel 0-6 and mode 0-5 only. mode=4 fullproxy
        and mode=5 hostonearm ARE public; sel 7-10 and mode 6 are enterprise-only
        and are gated off — this is the narrowing SWAP-05 made visible.
    """
    payload = _load_fixture(fixture_dir)
    adapter = version_adapters.get_version_adapter(
        _parse_capability_response(payload)
    )

    # Surface every version shares.
    assert adapter.supports_algorithm(0)  # round-robin
    assert adapter.supports_nat_mode(0)  # DNAT

    if expected_cls is version_adapters.PrimaryVersionAdapter:
        assert adapter.supports_algorithm(10)  # wrr-hash (enterprise-only)
        assert adapter.supports_nat_mode(4)  # fullproxy
        assert adapter.supports_nat_mode(6)  # aigw (enterprise-only)
    elif expected_cls is version_adapters.SecondVersionAdapter:
        # Prior enterprise release predates these additions -> fail closed.
        assert not adapter.supports_algorithm(10)
        assert not adapter.supports_nat_mode(4)
        assert not adapter.supports_nat_mode(6)
    elif expected_cls is version_adapters.OSSVersionAdapter:
        assert adapter.supports_algorithm(6)  # n3 — the public ceiling
        assert not adapter.supports_algorithm(7)  # reserved (enterprise-only)
        assert not adapter.supports_algorithm(10)  # wrr-hash (enterprise-only)
        assert adapter.supports_nat_mode(5)  # hostonearm — the public ceiling
        assert not adapter.supports_nat_mode(6)  # aigw (enterprise-only)
    else:  # pragma: no cover - guards against an unhandled new case
        raise AssertionError(
            f"no explicit API-surface expectation for {expected_cls.__name__}; "
            "add one rather than letting the case fall through"
        )


def test_unsupported_version_payload_fails_closed():
    """A synthetic unknown-version payload raises octavia-lib UnsupportedOptionError."""
    bogus = {"version": "v0.0-bogus", "buildInfo": "synthetic"}
    with pytest.raises(driver_exceptions.UnsupportedOptionError):
        _parse_capability_response(bogus)


def test_malformed_payload_fails_closed():
    """A payload missing the version field also fails closed (never silent)."""
    with pytest.raises(driver_exceptions.UnsupportedOptionError):
        _parse_capability_response({"buildInfo": "no-version-field"})


def test_unknown_version_key_through_factory_fails_closed():
    """get_version_adapter itself fails closed on an unknown key (D-07)."""
    with pytest.raises(driver_exceptions.UnsupportedOptionError):
        version_adapters.get_version_adapter("v0.0-bogus")


def test_public_oss_version_string_maps_without_a_pin():
    """SWAP-06's acceptance criterion, proved OFFLINE.

    A real public loxilb-io/loxilb build reports "0.9.8.8" at
    GET /netlox/v1/version. Feeding that recorded body through the same
    allowlist mapping the client uses must resolve the OSS adapter — with no
    `[loxilb] api_version` pin anywhere in the path. Before Phase 14.6 this
    payload raised UnsupportedOptionError (the D-09 defect).
    """
    payload = _load_fixture("OSS")

    assert _parse_capability_response(payload) == constants.LOXILB_VERSION_KEY_OSS

    adapter = version_adapters.get_version_adapter(
        _parse_capability_response(payload)
    )
    assert isinstance(adapter, version_adapters.OSSVersionAdapter)


def test_oss_fixture_version_string_has_no_v_prefix():
    """The recorded body must carry "0.9.8.8", never "v0.9.8.8".

    Upstream strips the leading v when stamping the binary
    (Makefile: `override VERSION:=$(patsubst v%,%,$(VERSION))`), and the
    allowlist lookup is an exact, unnormalized dict-key match. A v-prefixed
    fixture would fail closed exactly as the bug being fixed did. The git TAG
    in version-tags.yaml DOES carry the v — different record, different shape.
    """
    payload = _load_fixture("OSS")

    assert payload["version"] == "0.9.8.8"
    assert not payload["version"].startswith("v")
    assert payload["version"] in constants.SUPPORTED_LOXILB_VERSIONS
    assert "v0.9.8.8" not in constants.SUPPORTED_LOXILB_VERSIONS

    tags = _load_version_tags()
    assert tags["oss"]["tag"] == "v0.9.8.8"  # the TAG keeps its v


def test_asserted_keys_match_version_tags_yaml():
    """The version keys the contract asserts are the ones version-tags.yaml pins.

    Keeps the contract layer and the matrix-config swap point in lock-step: a
    drift between the fixtures' version keys and version-tags.yaml is a failure,
    not a silent mismatch. version-tags.yaml is a FOURTH carrier of the version
    identity (after constants.py, the capability.json fixtures and the cicd
    deploy scripts) — this is the assertion that keeps it honest.
    """
    tags = _load_version_tags()

    assert tags["oss"]["version_key"] == constants.LOXILB_VERSION_KEY_OSS
    assert tags["primary"]["version_key"] == constants.LOXILB_VERSION_KEY_PRIMARY
    assert tags["second"]["version_key"] == constants.LOXILB_VERSION_KEY_SECOND

    # Each tag entry points at the fixture whose recorded version maps to that key.
    for slot in ("primary", "second", "oss"):
        fixture_rel = tags[slot]["fixture"]
        with open(os.path.join(_CONTRACT_DIR, fixture_rel)) as fh:
            payload = json.load(fh)
        assert _parse_capability_response(payload) == tags[slot]["version_key"]
