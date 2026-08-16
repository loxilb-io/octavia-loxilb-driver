# tests/unit/schema/test_intent_models.py

"""SCHEMA-02 contract tests for Pydantic v2 intent models.

Covers the four ConfigDict guarantees: extra=ignore (CRUD models), frozen,
strict, from_attributes. SessionPersistence retains extra=forbid.
"""

import types

import pydantic
import pytest

from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.session_persistence import (
    SessionPersistence,
)


def test_extra_ignored() -> None:
    """Unknown fields are silently ignored (extra='ignore'); v1 policy is gate-enforced.

    Bug #12 / _adapter.py:19-20: the from_octavia adapter must tolerate the real
    (superset) octavia-lib + ORM contract and carry loadbalancer_id, so the CRUD
    intent models use extra='ignore' (NOT 'forbid'). The unknown field is dropped,
    not stored, and no ValidationError is raised.
    """
    lst = Listener(
        id="a",
        project_id="p",
        protocol="TCP",
        protocol_port=80,
        future_unknown_field="oops",
    )
    assert not hasattr(lst, "future_unknown_field")


def test_session_persistence_still_forbids_extra() -> None:
    """SessionPersistence retains extra='forbid' — unknown fields raise ValidationError."""
    with pytest.raises(pydantic.ValidationError, match="future_unknown_field"):
        SessionPersistence(type="SOURCE_IP", future_unknown_field="oops")


def test_immutable() -> None:
    """frozen=True: attribute assignment after construction raises."""
    lb = LoadBalancer(
        id="a",
        project_id="p",
        vip_address="10.0.0.1",
    )
    with pytest.raises(pydantic.ValidationError):
        lb.id = "b"


def test_strict_no_coercion() -> None:
    """strict=True: '80' is NOT coerced to 80; raises ValidationError."""
    with pytest.raises(pydantic.ValidationError):
        Listener(
            id="a",
            project_id="p",
            protocol="TCP",
            protocol_port="80",
        )


def test_from_attributes_octavia_lib_object() -> None:
    """from_attributes=True: model_validate accepts attribute-style objects."""
    obj = types.SimpleNamespace(
        id="a",
        name=None,
        description=None,
        project_id="p",
        vip_address="10.0.0.1",
        vip_port_id=None,
        vip_subnet_id=None,
        vip_network_id=None,
        admin_state_up=True,
        flavor_id=None,
        availability_zone=None,
        additional_vips=[],
        listeners=[],
    )
    lb = LoadBalancer.model_validate(obj)
    assert lb.id == "a"
    assert lb.project_id == "p"
    assert str(lb.vip_address) == "10.0.0.1"
    assert lb.admin_state_up is True


def test_literal_protocol_rejects_unknown() -> None:
    """Listener protocol Literal does NOT include SCTP (only pool/HM allow SCTP)."""
    with pytest.raises(pydantic.ValidationError):
        Listener(
            id="a",
            project_id="p",
            protocol="SCTP",
            protocol_port=80,
        )


def test_field_range_port() -> None:
    """protocol_port must be 1..65535."""
    with pytest.raises(pydantic.ValidationError):
        Listener(
            id="a",
            project_id="p",
            protocol="TCP",
            protocol_port=0,
        )
    with pytest.raises(pydantic.ValidationError):
        Listener(
            id="a",
            project_id="p",
            protocol="TCP",
            protocol_port=65536,
        )


def test_member_weight_range() -> None:
    """Member.weight must be 0..256."""
    with pytest.raises(pydantic.ValidationError):
        Member(
            id="m",
            project_id="p",
            pool_id="pool",
            address="10.0.0.2",
            protocol_port=80,
            weight=-1,
        )
    with pytest.raises(pydantic.ValidationError):
        Member(
            id="m",
            project_id="p",
            pool_id="pool",
            address="10.0.0.2",
            protocol_port=80,
            weight=257,
        )


def test_ipvany_invalid() -> None:
    """Member.address must be a valid IPv4/IPv6 address."""
    with pytest.raises(pydantic.ValidationError):
        Member(
            id="m",
            project_id="p",
            pool_id="pool",
            address="not-an-ip",
            protocol_port=80,
        )
