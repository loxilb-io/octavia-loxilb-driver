# tests/unit/schema/test_property.py

"""Hypothesis property test: reverse(forward(x)) produces consistent results for gated intents.

The round-trip test cannot assert full model_dump() equality because the reverse translator
reconstructs synthetic IDs (e.g., '{lb_id}-pool', '{lb_id}-member-0') rather than the original
UUIDs, and some fields are re-derived (healthmonitor delay is set to a default in the reverse
direction). The property test asserts the semantically meaningful fields survive the round-trip.
"""

import octavia_lib.api.drivers.exceptions as driver_exceptions
from hypothesis import given

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.translators.gate import validate_loxilb_compatible
from octavia_loxilb_driver.schema.translators.loxilb_to_octavia import (
    loxilb_service_to_octavia_lb,
)
from octavia_loxilb_driver.schema.translators.octavia_to_loxilb import (
    lb_to_loxilb_service,
)
from tests.unit.schema.strategies import st_load_balancer


def _ctx_for(intent: LoadBalancer) -> dict:
    """Build a mapping_context dict from the intent (simulates what controller-worker builds from DB).

    The controller-worker builds this via ResourceMappingStore.fetch_mapping_context()
    BEFORE calling the reverse translator. In this test helper, we derive it directly
    from the intent to simulate that behavior without a DB.
    """
    # Use the LB id as the service_name (matches lb_to_loxilb_service which sets name=intent.id)
    service_name = intent.id
    # Use first listener's protocol_port as the port
    port = intent.listeners[0].protocol_port if intent.listeners else 80
    # Recover original_protocol from the first listener
    original_protocol = intent.listeners[0].protocol if intent.listeners else "TCP"
    return {
        service_name: {
            "original_protocol": original_protocol,
            "octavia_id": intent.id,
            "project_id": intent.project_id,
            "vip": str(intent.vip_address),
            "port": port,
            "admin_state_up": intent.admin_state_up,
        }
    }


@given(st_load_balancer)
def test_roundtrip_after_gate(intent: LoadBalancer) -> None:
    """Property: forward -> reverse produces a consistent intent for all gate-compliant intents.

    Pre-filter via try/except to skip examples the gate rejects (the strategy is already
    biased to produce gate-compliant intents, but use assume to be safe). Equivalent to
    hypothesis.assume(_gate_passes(intent)).
    """
    # Pre-filter: skip examples that the gate rejects
    try:
        validate_loxilb_compatible(intent)
    except driver_exceptions.UnsupportedOptionError:
        return  # Skip — hypothesis.assume equivalent

    # Forward pass
    transport = lb_to_loxilb_service(intent)

    # Build mapping_context (controller-worker's job in production)
    mapping_context = _ctx_for(intent)

    # Reverse pass
    recovered = loxilb_service_to_octavia_lb(transport, mapping_context)

    # Assert semantically meaningful fields survive the round-trip
    # (full model_dump() equality is not expected — synthetic IDs differ)
    assert str(recovered.vip_address) == str(intent.vip_address), (
        "vip_address must survive round-trip"
    )
    assert recovered.admin_state_up == intent.admin_state_up, (
        "admin_state_up must survive round-trip"
    )
    assert recovered.project_id == intent.project_id, (
        "project_id must survive round-trip"
    )

    if intent.listeners:
        assert len(recovered.listeners) >= 1, "Must have at least one listener"
        recovered_listener = recovered.listeners[0]
        original_listener = intent.listeners[0]

        # Protocol recovery is the key MAP-03 contract
        assert recovered_listener.protocol == original_listener.protocol, (
            f"Listener protocol must survive round-trip via mapping_context.original_protocol. "
            f"Expected {original_listener.protocol}, got {recovered_listener.protocol}"
        )

        assert recovered_listener.protocol_port == original_listener.protocol_port, (
            "protocol_port must survive round-trip"
        )

        # Members survive
        if original_listener.default_pool:
            assert recovered_listener.default_pool is not None
            assert len(recovered_listener.default_pool.members) == len(
                original_listener.default_pool.members
            )
            for rec_m, orig_m in zip(
                recovered_listener.default_pool.members,
                original_listener.default_pool.members, strict=False,
            ):
                assert str(rec_m.address) == str(orig_m.address), (
                    "Member address must survive round-trip"
                )
                assert rec_m.protocol_port == orig_m.protocol_port, (
                    "Member protocol_port must survive round-trip"
                )
                assert rec_m.weight == orig_m.weight, (
                    "Member weight must survive round-trip"
                )
