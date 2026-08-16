# tests/unit/schema/test_loxilb_to_octavia.py

"""SCHEMA-03 reverse translator tests — fixture-driven round-trip tests."""

import json
from pathlib import Path

import pytest

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.translators.loxilb_to_octavia import (
    loxilb_service_to_octavia_lb,
)
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _load_fixture(name: str) -> dict:
    with open(FIXTURES_DIR / name) as f:
        return json.load(f)


def test_https_passthrough_reverse_recovers_original_protocol():
    """Reverse translator recovers original HTTPS protocol from mapping_context (MAP-03 payoff)."""
    data = _load_fixture("https_passthrough_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])
    mapping_context = data["mapping_context"]

    # Forward pass produces transport with protocol='tcp' (lossy)
    transport = lb_to_loxilb_service(intent)
    assert transport.to_dict()["serviceArguments"]["protocol"] == "tcp"

    # Reverse pass recovers original_protocol from mapping_context
    recovered = loxilb_service_to_octavia_lb(transport, mapping_context)

    # The listener protocol must be HTTPS (recovered from mapping_context.original_protocol)
    # NOT 'tcp' — this is the MAP-03 column's payoff
    assert recovered.listeners[0].protocol == "HTTPS", (
        "Reverse translator must recover original HTTPS protocol from mapping_context, "
        "not the lossy 'tcp' from the transport layer"
    )

    # The VIP address should match
    assert str(recovered.vip_address) == "10.0.0.102"


def test_tcp_rr_reverse_roundtrip():
    """Reverse translator produces an intent consistent with the original TCP fixture intent."""
    data = _load_fixture("tcp_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])
    mapping_context = data["mapping_context"]

    # Forward: intent -> transport
    transport = lb_to_loxilb_service(intent)

    # Reverse: transport + context -> intent
    recovered = loxilb_service_to_octavia_lb(transport, mapping_context)

    # Key fields that survive the round-trip
    assert str(recovered.vip_address) == str(intent.vip_address)
    assert recovered.admin_state_up == intent.admin_state_up
    assert recovered.project_id == intent.project_id
    assert recovered.listeners[0].protocol == "TCP"
    assert recovered.listeners[0].protocol_port == intent.listeners[0].protocol_port

    # Members survive the round-trip
    assert len(recovered.listeners[0].default_pool.members) == len(
        intent.listeners[0].default_pool.members
    )
    for recovered_m, original_m in zip(
        recovered.listeners[0].default_pool.members,
        intent.listeners[0].default_pool.members, strict=False,
    ):
        assert str(recovered_m.address) == str(original_m.address)
        assert recovered_m.protocol_port == original_m.protocol_port


def test_reverse_raises_key_error_on_missing_context():
    """loxilb_service_to_octavia_lb raises KeyError when mapping_context lacks the service_name key."""
    data = _load_fixture("tcp_rr_l2aap.json")
    intent = LoadBalancer.model_validate(data["intent"])
    transport = lb_to_loxilb_service(intent)

    with pytest.raises(KeyError, match="lb-tcp-rr-001"):
        # Empty context — programmer error, should surface as KeyError
        loxilb_service_to_octavia_lb(transport, {})
