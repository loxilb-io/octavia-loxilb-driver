# tests/unit/schema/test_octavia_to_loxilb.py

"""SCHEMA-03 forward translator tests — fixture-driven round-trip tests."""

import json
from pathlib import Path

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.translators.gate import validate_loxilb_compatible
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _load_fixture(name: str) -> dict:
    with open(FIXTURES_DIR / name) as f:
        return json.load(f)


def test_tcp_rr_l2aap_forward():
    """Forward translator produces the expected LoxiLB transport for the TCP/RR/L2-AAP fixture."""
    data = _load_fixture("tcp_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])

    # Pre-gate: must pass
    assert validate_loxilb_compatible(intent) is None

    transport = lb_to_loxilb_service(intent)

    # Use to_dict() for comparison — this is the wire-format dict that matches fixture JSON
    result = transport.to_dict()
    expected = data["loxilb_transport"]

    assert result == expected, (
        f"Forward translator output mismatch for tcp_rr_l2aap.\n"
        f"Expected: {expected}\n"
        f"Got: {result}"
    )


def test_http_rr_l2aap_forward_collapses_to_tcp():
    """HTTP fixture: transport-side protocol collapses to 'tcp'; intent protocol remains 'HTTP'."""
    data = _load_fixture("http_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])

    # Pre-gate: must pass
    assert validate_loxilb_compatible(intent) is None

    transport = lb_to_loxilb_service(intent)
    result = transport.to_dict()
    expected = data["loxilb_transport"]

    # The transport protocol must be 'tcp' (lossy projection)
    assert result["serviceArguments"]["protocol"] == "tcp", (
        "HTTP protocol must collapse to 'tcp' in transport"
    )

    # The intent protocol must remain 'HTTP' (no mutation — intent is frozen)
    assert intent.listeners[0].protocol == "HTTP", (
        "Forward translator must not mutate the intent (frozen Pydantic model)"
    )

    assert result == expected


def test_https_passthrough_rr_l2aap_forward_collapses():
    """HTTPS passthrough fixture: transport-side protocol collapses to 'tcp'; probetype is 'https'."""
    data = _load_fixture("https_passthrough_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])

    # Pre-gate: must pass (HTTPS passthrough without default_tls_container_ref is allowed)
    assert validate_loxilb_compatible(intent) is None

    transport = lb_to_loxilb_service(intent)
    result = transport.to_dict()
    expected = data["loxilb_transport"]

    # Transport protocol collapses HTTPS -> tcp
    assert result["serviceArguments"]["protocol"] == "tcp"

    # Probetype should be 'https' (HM type HTTPS maps to https probetype)
    assert result["serviceArguments"]["probetype"] == "https"

    # Intent protocol remains HTTPS (no mutation)
    assert intent.listeners[0].protocol == "HTTPS"

    assert result == expected
