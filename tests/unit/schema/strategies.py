# tests/unit/schema/strategies.py

"""Hypothesis strategy registry for Pydantic intent models (D-39).

Strategies are pre-filtered to produce only gate-compliant intents:
- connection_limit is always -1 (gate case 9b)
- admin_state_up is always True (gate case 9a)
- backup is always False (gate case 4)
- insert_headers is always {} (gate case 6)
- l7policies is always [] (gate case 7)
- session_persistence.type is SOURCE_IP only (gate cases 1, 2)
- protocol is from ['TCP', 'HTTP', 'HTTPS'] only (TERMINATED_HTTPS+ref triggers gate case 8)
- expected_codes is a single value or single range only (gate case 3)
- monitor_address is None (gate case 5 — simplest gate-compliant strategy)

Per RESEARCH §Claude's Discretion: single strategies.py registry (not per-model files).
"""

import hypothesis.strategies as st

from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener
from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool
from octavia_loxilb_driver.schema.octavia_intent.session_persistence import (
    SessionPersistence,
)


def _str_id() -> st.SearchStrategy:
    """Strategy producing valid non-empty string IDs (UUID-like)."""
    return st.uuids().map(str)


def _ip_address_str() -> st.SearchStrategy:
    """Strategy producing IPv4 address strings (IPvAnyAddress accepts str)."""
    return st.ip_addresses(v=4).map(str)


# Gate case 3 — single code or single range only
_EXPECTED_CODES_STRATEGY = st.sampled_from(["200", "201", "204", "200-204"])

# Gate-compliant HM types for the v1 core matrix
_HM_TYPE_STRATEGY = st.sampled_from(["HTTP", "HTTPS", "TCP", "UDP_CONNECT", "PING"])

# Gate-compliant listener protocols (TERMINATED_HTTPS excluded because gate case 8
# fires on TERMINATED_HTTPS + default_tls_container_ref; strategies never set ref)
_LISTENER_PROTOCOL_STRATEGY = st.sampled_from(["TCP", "HTTP", "HTTPS"])

# Gate-compliant pool protocols
_POOL_PROTOCOL_STRATEGY = st.sampled_from(["TCP", "HTTP", "HTTPS"])

# Gate-compliant lb_algorithms
_LB_ALGORITHM_STRATEGY = st.sampled_from(
    ["ROUND_ROBIN", "LEAST_CONNECTIONS", "SOURCE_IP", "SOURCE_IP_PORT"]
)

# Gate-compliant session persistence types
_SESSION_PERSISTENCE_TYPE_STRATEGY = st.sampled_from(["SOURCE_IP"])


st_session_persistence = st.builds(
    SessionPersistence,
    type=_SESSION_PERSISTENCE_TYPE_STRATEGY,
    cookie_name=st.none(),
    persistence_timeout=st.none(),
    persistence_granularity=st.none(),
)

st_health_monitor = st.builds(
    HealthMonitor,
    id=_str_id(),
    project_id=_str_id(),
    pool_id=_str_id(),
    type=_HM_TYPE_STRATEGY,
    delay=st.integers(min_value=1, max_value=60),
    timeout=st.integers(min_value=1, max_value=30),
    max_retries=st.integers(min_value=1, max_value=10),
    max_retries_down=st.integers(min_value=1, max_value=10),
    admin_state_up=st.just(True),
    expected_codes=_EXPECTED_CODES_STRATEGY,
    http_method=st.none(),
    url_path=st.none(),
    domain_name=st.none(),
)

st_member = st.builds(
    Member,
    id=_str_id(),
    project_id=_str_id(),
    pool_id=_str_id(),
    address=_ip_address_str(),
    protocol_port=st.integers(min_value=1, max_value=65535),
    weight=st.integers(min_value=0, max_value=256),
    admin_state_up=st.just(True),
    backup=st.just(False),          # gate case 4 — always False
    monitor_address=st.none(),      # gate case 5 — None is always compliant
    monitor_port=st.none(),
    subnet_id=st.none(),
)

st_pool = st.builds(
    Pool,
    id=_str_id(),
    name=st.none(),
    project_id=_str_id(),
    protocol=_POOL_PROTOCOL_STRATEGY,
    lb_algorithm=_LB_ALGORITHM_STRATEGY,
    admin_state_up=st.just(True),
    session_persistence=st.none(),  # SOURCE_IP only; None is simplest gate-compliant form
    members=st.lists(st_member, min_size=1, max_size=3),
    healthmonitor=st.one_of(st.none(), st_health_monitor),
)

st_listener = st.builds(
    Listener,
    id=_str_id(),
    project_id=_str_id(),
    protocol=_LISTENER_PROTOCOL_STRATEGY,
    protocol_port=st.integers(min_value=1, max_value=65535),
    connection_limit=st.just(-1),   # gate case 9b — always -1
    admin_state_up=st.just(True),
    default_pool=st.one_of(st.none(), st_pool),
    default_tls_container_ref=st.none(),  # gate case 8 — never set
    insert_headers=st.just({}),     # gate case 6 — always empty
    l7policies=st.just([]),         # gate case 7 — always empty
)

st_load_balancer = st.builds(
    LoadBalancer,
    id=_str_id(),
    name=st.none(),
    description=st.none(),
    project_id=_str_id(),
    vip_address=_ip_address_str(),
    vip_port_id=st.none(),
    vip_subnet_id=st.none(),
    vip_network_id=st.none(),
    admin_state_up=st.just(True),   # gate case 9a — always True
    flavor_id=st.none(),
    availability_zone=st.none(),
    additional_vips=st.just([]),
    listeners=st.lists(st_listener, min_size=1, max_size=2),
)
