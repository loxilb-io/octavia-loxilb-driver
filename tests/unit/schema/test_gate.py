# tests/unit/schema/test_gate.py

"""SCHEMA-04 gate tests — 9 cases enumerated in D-38 + case 10 from Plan 03-05."""

import json
from pathlib import Path

import octavia_lib.api.drivers.exceptions as driver_exceptions
import pytest

from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool
from octavia_loxilb_driver.schema.octavia_intent.session_persistence import (
    SessionPersistence,
)
from octavia_loxilb_driver.schema.translators.gate import validate_loxilb_compatible

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _make_member(
    member_id="m-001",
    address="192.168.1.10",
    protocol_port=8080,
    backup=False,
    monitor_address=None,
):
    return Member(
        id=member_id,
        project_id="proj-001",
        pool_id="pool-001",
        address=address,
        protocol_port=protocol_port,
        weight=1,
        backup=backup,
        monitor_address=monitor_address,
    )


def _make_hm(expected_codes="200", hm_type="TCP"):
    return HealthMonitor(
        id="hm-001",
        project_id="proj-001",
        pool_id="pool-001",
        type=hm_type,
        delay=5,
        timeout=3,
        max_retries=3,
        expected_codes=expected_codes,
    )


def _make_pool(
    session_persistence=None,
    members=None,
    healthmonitor=None,
):
    if members is None:
        members = [_make_member()]
    return Pool(
        id="pool-001",
        project_id="proj-001",
        protocol="TCP",
        lb_algorithm="ROUND_ROBIN",
        session_persistence=session_persistence,
        members=members,
        healthmonitor=healthmonitor,
    )


def _make_listener(
    protocol="TCP",
    protocol_port=80,
    connection_limit=-1,
    insert_headers=None,
    l7policies=None,
    default_tls_container_ref=None,
    default_pool=None,
):
    if insert_headers is None:
        insert_headers = {}
    if l7policies is None:
        l7policies = []
    return Listener(
        id="listener-001",
        project_id="proj-001",
        protocol=protocol,
        protocol_port=protocol_port,
        connection_limit=connection_limit,
        insert_headers=insert_headers,
        l7policies=l7policies,
        default_tls_container_ref=default_tls_container_ref,
        default_pool=default_pool,
    )


def _make_lb(admin_state_up=True, listeners=None):
    if listeners is None:
        listeners = []
    return LoadBalancer(
        id="lb-001",
        project_id="proj-001",
        vip_address="10.0.0.100",
        admin_state_up=admin_state_up,
        listeners=listeners,
    )


# --- Case builders: each returns (lb_factory, expect_raise, expected_substring) ---

_CASES = [
    # case-1: HTTP_COOKIE session persistence
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        session_persistence=SessionPersistence(type="HTTP_COOKIE")
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "HTTP_COOKIE",
        id="case-1-http-cookie",
    ),
    # case-2: APP_COOKIE session persistence
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        session_persistence=SessionPersistence(type="APP_COOKIE")
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "APP_COOKIE",
        id="case-2-app-cookie",
    ),
    # case-3: multi-value expected_codes (comma-separated)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        healthmonitor=_make_hm(expected_codes="200,201")
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "expected_codes",
        id="case-3-multi-code-comma",
    ),
    # case-3b: multi-value expected_codes (multi-hyphen range)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        healthmonitor=_make_hm(expected_codes="200-204-208")
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "expected_codes",
        id="case-3b-multi-hyphen",
    ),
    # case-4: Member.backup=True
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        members=[_make_member(backup=True)]
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "backup",
        id="case-4-member-backup",
    ),
    # case-5: monitor_address set and != address
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        members=[
                            _make_member(address="10.0.0.1", monitor_address="10.0.0.99")
                        ]
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "monitor_address",
        id="case-5-monitor-address-differs",
    ),
    # case-5 pass: monitor_address=None (should not raise)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        members=[_make_member(address="10.0.0.1", monitor_address=None)]
                    )
                )
            ]
        ),
        type(None),
        "",
        id="case-5-monitor-address-none-passes",
    ),
    # case-5 pass: monitor_address == address (should not raise)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        members=[
                            _make_member(
                                address="10.0.0.1", monitor_address="10.0.0.1"
                            )
                        ]
                    )
                )
            ]
        ),
        type(None),
        "",
        id="case-5-monitor-address-equal-passes",
    ),
    # case-6: insert_headers non-empty
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(insert_headers={"X-Foo": "bar"})
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "insert_headers",
        id="case-6-insert-headers",
    ),
    # case-7: l7policies non-empty
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(l7policies=[{"name": "p1"}])
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "l7policies",
        id="case-7-l7policies",
    ),
    # case-8: TERMINATED_HTTPS with default_tls_container_ref
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    protocol="TERMINATED_HTTPS",
                    protocol_port=443,
                    default_tls_container_ref="ref-abc",
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "TERMINATED_HTTPS",
        id="case-8-terminated-https-with-ref",
    ),
    # case-8 pass: HTTPS passthrough (no default_tls_container_ref)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    protocol="HTTPS",
                    protocol_port=443,
                    default_tls_container_ref=None,
                )
            ]
        ),
        type(None),
        "",
        id="case-8-https-passthrough-passes",
    ),
    # case-9a (B2 re-scope, bug #48): LoadBalancer.admin_state_up=False is now
    # ACCEPTED at create. Previously this raised UnsupportedOptionError, which
    # made octavia-core orphan the already-allocated Neutron VIP port (DB-only
    # rollback) -> tearDownClass network-delete 409. The driver now provisions a
    # disabled LB and reports operating_status=OFFLINE; no child loxilb rule is
    # programmed while admin-down. GAP-LX-022 remains OPEN only for the in-place
    # toggle of a LIVE (already-programmed) LB (delete+recreate limitation).
    pytest.param(
        lambda: _make_lb(admin_state_up=False),
        type(None),
        "",
        id="case-9a-admin-state-up-false-now-accepted",
    ),
    # case-9b: Listener.connection_limit != -1
    pytest.param(
        lambda: _make_lb(
            listeners=[_make_listener(connection_limit=100)]
        ),
        driver_exceptions.UnsupportedOptionError,
        "GAP-LX-006",
        id="case-9b-connection-limit-set",
    ),
    # case-9b pass: connection_limit=-1 (should not raise)
    pytest.param(
        lambda: _make_lb(
            listeners=[_make_listener(connection_limit=-1)]
        ),
        type(None),
        "",
        id="case-9b-connection-limit-minus1-passes",
    ),
    # case-10: TLS-HELLO health monitor type (CONTRACT-08 / GAP-LX-017, Plan 03-05)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        healthmonitor=_make_hm(hm_type="TLS-HELLO")
                    )
                )
            ]
        ),
        driver_exceptions.UnsupportedOptionError,
        "TLS-HELLO",
        id="case-10-tls-hello-hm-type",
    ),
    # case-10 pass: TCP health monitor type (should not raise)
    pytest.param(
        lambda: _make_lb(
            listeners=[
                _make_listener(
                    default_pool=_make_pool(
                        healthmonitor=_make_hm(hm_type="TCP")
                    )
                )
            ]
        ),
        type(None),
        "",
        id="case-10-tcp-hm-type-passes",
    ),
]


@pytest.mark.parametrize("lb_factory,exc_type,expected_substring", _CASES)
def test_gate_cases(lb_factory, exc_type, expected_substring):
    """Gate parametrized test covering all D-38 cases plus Plan 03-05 additions."""
    intent = lb_factory()

    if exc_type is type(None):
        # Happy path: should return None without raising
        result = validate_loxilb_compatible(intent)
        assert result is None
    else:
        with pytest.raises(exc_type, match=expected_substring):
            validate_loxilb_compatible(intent)


def test_gate_happy_fixture():
    """Gate passes for the tcp_rr_l2aap fixture intent (happy-path control)."""
    fixture_path = FIXTURES_DIR / "tcp_rr_l2aap.json"
    with open(fixture_path) as f:
        data = json.load(f)

    intent = LoadBalancer.model_validate(data["intent"])
    result = validate_loxilb_compatible(intent)
    assert result is None


def test_gate_raises_unsupported_option_error_not_internal_class():
    """Gate raises octavia_lib's UnsupportedOptionError, NOT internal LoxiLBValidationException."""
    import octavia_lib.api.drivers.exceptions as driver_exceptions

    # case-9b (connection_limit) is a still-rejected case after the #48 B2
    # re-scope relaxed case-9a (admin_state_up=False is now accepted at create).
    intent = _make_lb(listeners=[_make_listener(connection_limit=100)])
    with pytest.raises(driver_exceptions.UnsupportedOptionError):
        validate_loxilb_compatible(intent)


def test_gate_accepts_admin_state_up_false_at_create():
    """#48 B2: admin_state_up=False at create no longer raises (VIP-port leak fix).

    Synchronously raising UnsupportedOptionError from loadbalancer_create made
    octavia-core orphan the already-allocated octavia-owned Neutron VIP port
    (its error path rolls back only the DB transaction). Accepting the disabled
    LB lets octavia's normal create/delete lifecycle free the VIP port.
    """
    intent = _make_lb(admin_state_up=False)
    assert validate_loxilb_compatible(intent) is None


def test_case_9b_message_contains_gap_lx_026():
    """Case 9b message must reference BOTH GAP-LX-006 AND GAP-LX-026 (D-38)."""
    intent = _make_lb(listeners=[_make_listener(connection_limit=100)])
    with pytest.raises(
        driver_exceptions.UnsupportedOptionError,
        match="GAP-LX-026",
    ):
        validate_loxilb_compatible(intent)
