"""Per-LoxiLB-version API adapters + factory (MATRIX-01 / D-07).

This is the runtime routing layer that lets the live 8-combo matrix run against
the primary LoxiLB version while the offline contract layer (Plan 06-02)
validates a second version with no second live stack.

Design (mirrors the ``LoxiLBAPIClient._setup_authentication`` if/elif dispatch
shape):

  - ``BaseVersionAdapter`` defines the common method surface.
  - THREE concrete adapters, one per internal version key. They differ ONLY
    where the LoxiLB builds' API surfaces genuinely differ — the set of
    supported load-balance algorithm selectors (``sel``) and NAT ``mode``
    values grew across LoxiLB releases. We do NOT invent surface; we gate the
    real enum values.

      * ``OSSVersionAdapter`` (key ``oss``) — PUBLIC ``loxilb-io/loxilb``
        builds. Since Phase 14.6 (SWAP-05 regenerated the client from the
        public spec) this is the ONLY adapter whose sets are still DERIVABLE
        from the vendored swagger (``3rdparty/loxilb/api/swagger.yml``,
        definitions key ``LoadbalanceEntry.serviceArguments`` -> generated
        model ``LoadbalanceEntryServiceArguments``): ``sel`` 0-6, ``mode`` 0-5.
        Reached by auto-discovery AND by
        ``LoxiLBAPIClient._select_adapter_by_endpoint_probe()`` when
        ``/version`` is unavailable.
      * ``PrimaryVersionAdapter`` (``v6.0``) / ``SecondVersionAdapter``
        (``v5.9``) — ENTERPRISE builds. Their wider sets (``sel`` 7-10,
        ``mode`` 6) are ABSENT from the vendored public swagger and can no
        longer be re-derived from it. Reachable ONLY via an explicit
        ``[loxilb] api_version`` pin; auto-discovery never selects them.

  - ``get_version_adapter(version_key)`` dispatches on the internal version key
    and raises ``octavia_lib.api.drivers.exceptions.UnsupportedOptionError``
    (NOT a LoxiLB* internal type — Phase 3 CONTRACT-13 deleted the shadow) for
    any key not in ``SUPPORTED_LOXILB_VERSIONS``. Fails closed, never silent.
"""

from typing import ClassVar

import octavia_lib.api.drivers.exceptions as driver_exceptions
from oslo_log import log as logging

from octavia_loxilb_driver.common import constants

LOG = logging.getLogger(__name__)


class BaseVersionAdapter:
    """Common interface every per-version adapter implements.

    Sub-classes set ``version_key`` and the supported-feature sets. Code paths
    that depend on a version-gated LoxiLB capability consult these sets rather
    than branching on a raw version string (keeps the trust boundary narrow:
    only the fixed adapter set is reachable — T-06-01).
    """

    #: Internal version key this adapter serves (from SUPPORTED_LOXILB_VERSIONS).
    version_key: ClassVar[str] = ""

    #: Supported ``LoadbalanceEntry.serviceArguments.sel`` (load-balance
    #: algorithm) enum values.
    supported_algorithms: ClassVar[set[int]] = set()

    #: Supported ``LoadbalanceEntry.serviceArguments.mode`` (NAT mode) enum values.
    supported_nat_modes: ClassVar[set[int]] = set()

    #: Merged/in-progress LoxiLB gap-ids (docs/loxilb-gap-register.md) this
    #: version actually ships. D-02 capability gate: an absent gap is fail-closed
    #: (empty default -> ``supports_gap`` returns False) so downstream code raises
    #: ``UnsupportedOptionError`` rather than silently honoring a field the active
    #: version cannot deliver (T-08-01). Uses gap-id STRINGS, not ad-hoc booleans,
    #: to stay traceable to the gap register. Mirrors ``supported_algorithms``.
    supported_gaps: ClassVar[set[str]] = set()

    def supports_algorithm(self, sel: int) -> bool:
        """Whether this LoxiLB version accepts the given ``sel`` algorithm."""
        return sel in self.supported_algorithms

    def supports_nat_mode(self, mode: int) -> bool:
        """Whether this LoxiLB version accepts the given NAT ``mode``."""
        return mode in self.supported_nat_modes

    def supports_gap(self, gap_id: str) -> bool:
        """Whether this LoxiLB version ships the capability for ``gap_id``.

        Fail-closed: an unknown/absent gap returns ``False`` so the caller gates
        the feature off (raises ``UnsupportedOptionError`` for an operator-
        requested option, or falls back to the existing path for additive
        consumers) — never a silent downgrade (D-01/D-02).
        """
        return gap_id in self.supported_gaps


class OSSVersionAdapter(BaseVersionAdapter):
    """Adapter for PUBLIC loxilb-io/loxilb builds (Phase 14.6 / SWAP-06).

    Serves every version string in ``SUPPORTED_LOXILB_VERSIONS`` that maps to
    ``LOXILB_VERSION_KEY_OSS``: ``0.9.8.8`` (the v0.9.8.8 release qcow2/.deb/
    ghcr image), ``0.9.8.6-beta`` (ghcr ``:v0.9.8.6`` and ``:v0.9.8.7``, whose
    ``const Version`` is stale) and ``0.9.8-dev`` (ghcr ``:latest`` / source
    builds). Note none of them carries a leading ``v`` — upstream strips it
    when stamping the binary; see ``common.constants.LOXILB_OSS_VERSION``.

    Capability sets are DERIVED FROM THE VENDORED PUBLIC SPEC
    (``3rdparty/loxilb/api/swagger.yml``, definitions key
    ``LoadbalanceEntry.serviceArguments`` -> generated models
    ``LoadbalanceEntryServiceArgumentsSel`` / ``...Mode``), not copied from the
    enterprise adapters:
      sel  0-6 (rr, hash, priority/wrr, persist, lc, n2, n3)
      mode 0-5 (DNAT, onearm, fullnat, dsr, fullproxy, hostonearm)
    The enterprise-only additions — ``sel`` 7-10 (reserved, chwbl, gpuaware,
    wrr-hash) and ``mode`` 6 (aigw) — are ABSENT from the public spec (the
    regenerated enums stop at ``VALUE_6`` / ``VALUE_5``) and are therefore
    gated off here. This is also the adapter reached by
    ``LoxiLBAPIClient._select_adapter_by_endpoint_probe()`` when ``/version``
    is unavailable, so an unknown old build is gated by the NARROW surface —
    the conservative direction only.

    ``supported_gaps`` follows the 08-SWAGGER-DECISION D-02 capability gate and
    is justified against the public spec: endpoint ``oper`` (GAP-LX-015) and
    get-by-tuple DELETE/GET (GAP-LX-002) are present; native opaque id
    (GAP-LX-001), per-resource status (GAP-LX-004), in-place PATCH
    (GAP-LX-023) / admin_state toggle (GAP-LX-022) and the five phase-73 gaps
    (020/003/025/012/013) are absent -> fail-closed off.
    """

    version_key: ClassVar[str] = constants.LOXILB_VERSION_KEY_OSS
    supported_algorithms: ClassVar[set[int]] = {0, 1, 2, 3, 4, 5, 6}
    supported_nat_modes: ClassVar[set[int]] = {0, 1, 2, 3, 4, 5}
    supported_gaps: ClassVar[set[str]] = {"GAP-LX-002", "GAP-LX-015"}


class PrimaryVersionAdapter(BaseVersionAdapter):
    """Adapter for the primary ENTERPRISE LoxiLB version (pin-only).

    Full algorithm + NAT-mode surface of the enterprise build:
      sel  0-10 (rr, hash, priority/wrr, persist, lc, n2, n3, reserved, chwbl,
                 gpuaware, wrr-hash)
      mode 0-6  (DNAT, onearm, fullnat, dsr, fullproxy, hostonearm, aigw)

    These sets describe the ENTERPRISE build. Since Phase 14.6 SWAP-05
    regenerated ``_loxilb_api`` from the PUBLIC spec, ``sel`` 7-10 and
    ``mode`` 6 no longer exist in the vendored swagger and the sets here can no
    longer be re-derived from it — they are retained deliberately, because the
    enterprise build genuinely accepts them and the internal AWS testbed
    depends on it. Do NOT narrow them to the public surface: that would make
    the driver reject valid enterprise features.

    Reachable ONLY via an explicit ``[loxilb] api_version = v6.0`` pin (see the
    "pin-only sentinels" note in ``constants.SUPPORTED_LOXILB_VERSIONS``; the
    three ``cicd/octavia-aws-testbed/deploy-loxilb-*.sh`` scripts write it).
    No build has ever reported ``v6.0`` from ``GET /version``, so
    auto-discovery never selects this adapter, and since Phase 14.6 the
    ``/version``-unavailable probe fallback resolves to ``OSSVersionAdapter``
    (the narrower surface) instead of this one.
    """

    version_key: ClassVar[str] = constants.LOXILB_VERSION_KEY_PRIMARY
    supported_algorithms: ClassVar[set[int]] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
    supported_nat_modes: ClassVar[set[int]] = {0, 1, 2, 3, 4, 5, 6}
    #: Pinned v6.0 vendored swagger surface (08-SWAGGER-DECISION.md = path 2).
    #: Only get-by-tuple (GAP-LX-002, already used) and the endpoint ``oper`` op
    #: (GAP-LX-015, batch member) are present. native-id (GAP-LX-001),
    #: per-resource status (GAP-LX-004), in-place PATCH (GAP-LX-023) /
    #: admin_state toggle (GAP-LX-022), and the 5 in-progress phase-73 gaps
    #: (020/003/025/012/013) are ABSENT from this swagger -> fail-closed off.
    supported_gaps: ClassVar[set[str]] = {"GAP-LX-002", "GAP-LX-015"}


class SecondVersionAdapter(BaseVersionAdapter):
    """Adapter for the second (prior-release) ENTERPRISE LoxiLB version (pin-only).

    Narrower than the primary: the prior release predates the newest enum
    additions (no ``wrr-hash`` sel=10, no ``aigw`` NAT mode=6 / ``fullproxy``
    mode=4). These deltas are the real reason a per-version adapter exists — a
    payload valid against the primary version must be rejected (fail closed)
    against the second version where the capability is absent.

    Like ``PrimaryVersionAdapter``, these sets describe an ENTERPRISE build.
    ``sel`` 7-9 are ABSENT from the vendored public swagger (Phase 14.6
    SWAP-05) and so cannot be re-derived from it; they are retained
    deliberately rather than narrowed. This adapter is reachable ONLY via an
    explicit ``[loxilb] api_version = v5.9`` pin — ``v5.9`` is a pin-only
    sentinel in ``constants.SUPPORTED_LOXILB_VERSIONS``, never a discovery key.
    """

    version_key: ClassVar[str] = constants.LOXILB_VERSION_KEY_SECOND
    supported_algorithms: ClassVar[set[int]] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
    supported_nat_modes: ClassVar[set[int]] = {0, 1, 2, 3, 5}


#: Dispatch table keyed on the internal version key. ``oss`` is first: the
#: public build is the primary case since Phase 14.6.
_ADAPTERS = {
    constants.LOXILB_VERSION_KEY_OSS: OSSVersionAdapter,
    constants.LOXILB_VERSION_KEY_PRIMARY: PrimaryVersionAdapter,
    constants.LOXILB_VERSION_KEY_SECOND: SecondVersionAdapter,
}


def get_version_adapter(version_key: str) -> BaseVersionAdapter:
    """Return the per-version adapter instance for ``version_key``.

    Args:
        version_key: An internal LoxiLB version key (a value of
            ``SUPPORTED_LOXILB_VERSIONS``).

    Returns:
        A concrete ``BaseVersionAdapter`` subclass instance.

    Raises:
        octavia_lib.api.drivers.exceptions.UnsupportedOptionError: if
            ``version_key`` is not a known/supported version (fails closed —
            never falls back to a default adapter). D-07 "not silent".
    """
    adapter_cls = _ADAPTERS.get(version_key)
    if adapter_cls is None:
        supported = sorted(set(constants.SUPPORTED_LOXILB_VERSIONS.values()))
        LOG.error(
            f"loxilb: unsupported LoxiLB version key '{version_key}'. "
            f"Supported keys: {supported}"
        )
        raise driver_exceptions.UnsupportedOptionError(
            user_fault_string=(
                f"Unsupported LoxiLB version '{version_key}'. "
                f"Supported versions: {supported}."
            ),
            operator_fault_string=(
                f"MATRIX-01/D-07: no version adapter for key '{version_key}'. "
                f"Discovery/pin must map to one of {supported} "
                "(see [loxilb] api_version and SUPPORTED_LOXILB_VERSIONS)."
            ),
        )
    return adapter_cls()
