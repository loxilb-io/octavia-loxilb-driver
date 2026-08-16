# octavia_loxilb_driver/schema/translators/gate.py

"""Pre-translation gate: raise octavia-lib UnsupportedOptionError for LoxiLB-incompatible intents (D-38)."""

from collections.abc import Callable
from typing import Any

import octavia_lib.api.drivers.exceptions as driver_exceptions
from oslo_log import log as logging

from octavia_loxilb_driver.schema.octavia_intent.load_balancer import LoadBalancer

LOG = logging.getLogger(__name__)


def _resolve_supports_gap(adapter: Any) -> Callable[[str], bool]:
    """Resolve a ``supports_gap(gap_id) -> bool`` callable from ``adapter``.

    D-02 fail-closed contract (08-03 Task 1, Security T-08-05):

      - ``adapter`` is ``None`` (absent at the call site) -> return a callable
        that is always ``False`` so the conditional cases still raise.
      - ``adapter`` is a ``BaseVersionAdapter`` (has ``supports_gap``) -> use it.
      - ``adapter`` is itself a ``supports_gap`` callable -> use it directly.

    A False/absent capability must still raise ``UnsupportedOptionError`` — never
    a silent downgrade.
    """
    if adapter is None:
        return lambda gap_id: False
    supports = getattr(adapter, "supports_gap", None)
    if callable(supports):
        supports_fn: Callable[[str], bool] = supports
        return supports_fn
    if callable(adapter):
        adapter_fn: Callable[[str], bool] = adapter
        return adapter_fn
    # Unknown shape: fail closed.
    return lambda gap_id: False


def validate_loxilb_compatible(
    intent: LoadBalancer, adapter: Any | None = None
) -> None:
    """Walk the intent tree once. Raise UnsupportedOptionError on any of the cases (D-38).

    Phase 2 cases (D-38):
      1. Pool.session_persistence.type == 'HTTP_COOKIE'
      2. Pool.session_persistence.type == 'APP_COOKIE'
      3. HealthMonitor.expected_codes is multi-valued (comma OR multiple hyphen ranges)
      4. Member.backup == True (GAP-LX-012 — in-progress; CONDITIONAL on supports_gap)
      5. Member.monitor_address set and != Member.address (GAP-LX-013 — CONDITIONAL)
      6. Listener.insert_headers non-empty
      7. Listener.l7policies non-empty
      8. Listener.protocol == 'TERMINATED_HTTPS' with default_tls_container_ref set
      9b. Listener.connection_limit != -1 (GAP-LX-006, GAP-LX-026)

    Phase 3 Plan 05 additions (CONTRACT-08 closure):
      10. HealthMonitor.type == 'TLS-HELLO' (GAP-LX-017)

    Phase 8 Plan 03 (D-02 capability gate, UPTAKE-01):
      ``adapter`` is the active LoxiLB version adapter (or a ``supports_gap``
      callable). Cases 4 and 5 are *in-progress* merged gaps and now raise ONLY
      when the active version reports the gap unsupported — they pass when the
      version advertises it (GAP-LX-012 / GAP-LX-013). Absent/None adapter is
      fail-closed (treated as supports_gap->False, so cases 4/5 still raise —
      Security T-08-05, no silent downgrade). Cases 1/2/3/6/7/8/9b/10 stay
      UNCONDITIONAL (scoped v1.x/v2 rejections, not merged gaps).

    Bug #48 (B2 re-scope of GAP-LX-022): case-9a (LoadBalancer.admin_state_up ==
    False) is NO LONGER rejected here. Synchronously raising from
    ``loadbalancer_create`` after octavia-core had already allocated the
    octavia-owned Neutron VIP port made octavia orphan that port (its error path
    rolls back only the DB transaction), which pinned the tenant VIP network and
    produced tearDownClass network-delete 409s. A create-time admin_state_up=False
    is honorable WITHOUT the missing LoxiLB in-place toggle: the driver provisions
    the LB, reports operating_status=OFFLINE, and simply does not program a child
    loxilb rule while admin-down (there is no rule at standalone LB create; the
    listener/member drivers already gate rule programming on admin_state_up).
    GAP-LX-022 stays OPEN only for the genuine in-place toggle of a LIVE
    (already-programmed) LB (delete+recreate limitation, tied to GAP-LX-023).

    Returns None if the intent is LoxiLB-compatible. Raises otherwise.
    """
    supports_gap = _resolve_supports_gap(adapter)
    for listener in intent.listeners:
        # Case 9b — connection_limit != -1 (GAP-LX-006, GAP-LX-026)
        if listener.connection_limit != -1:
            LOG.warning(
                "loxilb:gate-reject case-9b field=connection_limit value=%s listener_id=%s",
                listener.connection_limit,
                listener.id,
            )
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    f"Listener.connection_limit={listener.connection_limit} is not supported "
                    "by LoxiLB. Use connection_limit=-1 (unlimited). "
                    "Tracked in GAP-LX-006 and GAP-LX-026."
                ),
                operator_fault_string=(
                    "LoxiLB has no per-service connection-limit field. "
                    "The /config/policy two-rate three-color metering is port-attached, "
                    "not service-attached (GAP-LX-026). Per-listener connection limit is "
                    "not implementable (GAP-LX-006). "
                    "See docs/loxilb-gap-register.md GAP-LX-006 and GAP-LX-026."
                ),
            )

        # Case 6 — insert_headers non-empty
        if listener.insert_headers:
            LOG.warning(
                "loxilb:gate-reject case-6 field=insert_headers listener_id=%s",
                listener.id,
            )
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    "Listener.insert_headers is not supported by LoxiLB. "
                    "HTTP header insertion requires L7 processing which LoxiLB does not "
                    "support in v1."
                ),
                operator_fault_string=(
                    "LoxiLB v1 operates at L4 (TCP/UDP) and does not support "
                    "insert_headers (HTTP header injection). Remove insert_headers from "
                    "the listener configuration."
                ),
            )

        # Case 7 — l7policies non-empty
        if listener.l7policies:
            LOG.warning(
                "loxilb:gate-reject case-7 field=l7policies listener_id=%s",
                listener.id,
            )
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    "Listener.l7policies is not supported by LoxiLB v1. "
                    "L7 policy routing is planned for LoxiLB v2."
                ),
                operator_fault_string=(
                    "LoxiLB v1 does not support L7 policy routing (l7policies). "
                    "Remove l7policies from the listener configuration. "
                    "L7 support is tracked for LoxiLB v2."
                ),
            )

        # Case 8 — TERMINATED_HTTPS with default_tls_container_ref
        if (
            listener.protocol == "TERMINATED_HTTPS"
            and listener.default_tls_container_ref
        ):
            LOG.warning(
                "loxilb:gate-reject case-8 field=protocol/default_tls_container_ref "
                "listener_id=%s protocol=%s",
                listener.id,
                listener.protocol,
            )
            raise driver_exceptions.UnsupportedOptionError(
                user_fault_string=(
                    "Listener.protocol=TERMINATED_HTTPS with a TLS container reference "
                    "is not supported by LoxiLB v1. "
                    "HTTPS passthrough (protocol=HTTPS without default_tls_container_ref) "
                    "is supported. TLS termination is planned for LoxiLB v1.x."
                ),
                operator_fault_string=(
                    "LoxiLB v1 does not support TLS termination (TERMINATED_HTTPS + "
                    "default_tls_container_ref). Use protocol=HTTPS for passthrough, or "
                    "remove the TLS container reference. TLS termination support is tracked "
                    "for LoxiLB v1.x."
                ),
            )

        if listener.default_pool:
            pool = listener.default_pool

            # Cases 1, 2 — HTTP_COOKIE / APP_COOKIE session persistence
            if pool.session_persistence and pool.session_persistence.type in (
                "HTTP_COOKIE",
                "APP_COOKIE",
            ):
                sp_type = pool.session_persistence.type
                LOG.warning(
                    "loxilb:gate-reject case-%s field=session_persistence.type "
                    "value=%s pool_id=%s",
                    "1" if sp_type == "HTTP_COOKIE" else "2",
                    sp_type,
                    pool.id,
                )
                raise driver_exceptions.UnsupportedOptionError(
                    user_fault_string=(
                        f"Pool.session_persistence.type={sp_type} is not supported by "
                        "LoxiLB. Only SOURCE_IP session persistence is supported."
                    ),
                    operator_fault_string=(
                        f"LoxiLB does not support cookie-based session persistence "
                        f"({sp_type}). LoxiLB only supports IP-based persistence "
                        "(SOURCE_IP / sel=3). Remove the session_persistence configuration "
                        f"or change type to SOURCE_IP."
                    ),
                )

            for member in pool.members:
                # Case 4 — Member.backup=True (GAP-LX-012, in-progress).
                # D-02: raise ONLY when the active version lacks the capability;
                # pass when supported. Fail-closed on absent adapter.
                if member.backup and not supports_gap("GAP-LX-012"):
                    LOG.warning(
                        "loxilb:gate-reject case-4 field=backup value=%s member_id=%s",
                        member.backup,
                        member.id,
                    )
                    raise driver_exceptions.UnsupportedOptionError(
                        user_fault_string=(
                            "Member.backup=True is not supported by LoxiLB. "
                            "LoxiLB does not have a dedicated backup member concept."
                        ),
                        operator_fault_string=(
                            "LoxiLB has no backup member endpoint concept. "
                            "Remove backup=True from the member configuration."
                        ),
                    )

                # Case 5 — non-trivial Member.monitor_address (GAP-LX-013,
                # in-progress). D-02: conditional on supports_gap, fail-closed.
                if (
                    member.monitor_address is not None
                    and member.monitor_address != member.address
                    and not supports_gap("GAP-LX-013")
                ):
                    LOG.warning(
                        "loxilb:gate-reject case-5 field=monitor_address "
                        "value=%s address=%s member_id=%s",
                        member.monitor_address,
                        member.address,
                        member.id,
                    )
                    raise driver_exceptions.UnsupportedOptionError(
                        user_fault_string=(
                            "Member.monitor_address set to a different address than "
                            "Member.address is not supported by LoxiLB. "
                            "LoxiLB probes the member's endpoint_ip directly."
                        ),
                        operator_fault_string=(
                            "LoxiLB health probes target the endpoint_ip (Member.address). "
                            "A separate monitor_address is not supported. "
                            "Remove monitor_address or set it equal to Member.address."
                        ),
                    )

            if pool.healthmonitor:
                # Case 3 — multi-valued expected_codes
                # Reject: comma-separated values ("200,201") OR more than one hyphen range
                # ("200-204-208" has split("-") length > 2)
                ec = pool.healthmonitor.expected_codes
                if ec and ("," in ec or len(ec.split("-")) > 2):
                    LOG.warning(
                        "loxilb:gate-reject case-3 field=expected_codes value=%s hm_id=%s",
                        ec,
                        pool.healthmonitor.id,
                    )
                    raise driver_exceptions.UnsupportedOptionError(
                        user_fault_string=(
                            f"HealthMonitor.expected_codes='{ec}' is multi-valued, which "
                            "is not supported by LoxiLB. Use a single code (e.g. '200') "
                            "or a single range (e.g. '200-204')."
                        ),
                        operator_fault_string=(
                            f"LoxiLB health probes support a single expected_codes value "
                            f"or a single range. Multi-value expected_codes='{ec}' is not "
                            "supported. Simplify to a single status code or range."
                        ),
                    )

                # Case 10 — TLS-HELLO health monitor type (GAP-LX-017)
                # LoxiLB probes are configured per endpoint_ip; the TLS-HELLO probe
                # requires a TLS handshake initiation which LoxiLB does not support.
                if pool.healthmonitor.type == "TLS-HELLO":
                    LOG.warning(
                        "loxilb:gate-reject case-10 field=type value=TLS-HELLO hm_id=%s",
                        pool.healthmonitor.id,
                    )
                    raise driver_exceptions.UnsupportedOptionError(
                        user_fault_string=(
                            "HealthMonitor.type=TLS-HELLO is not supported by LoxiLB v1. "
                            "Use HTTP, HTTPS, TCP, PING, or UDP_CONNECT instead. "
                            "Tracked in GAP-LX-017."
                        ),
                        operator_fault_string=(
                            "LoxiLB does not support TLS-HELLO health probe type "
                            "(GAP-LX-017). TLS handshake probes require TLS termination "
                            "which is not available in LoxiLB v1. "
                            "See docs/loxilb-gap-register.md GAP-LX-017."
                        ),
                    )
