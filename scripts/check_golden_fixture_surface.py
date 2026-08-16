#!/usr/bin/env python3
"""Lock the golden fixtures to the PUBLIC LoxiLB API surface - Phase 14.6 SWAP-05.

The three `tests/unit/schema/fixtures/*_l2aap.json` fixtures assert exact dict
equality against the forward translator's output, so their `loxilb_transport`
block is a hand-maintained mirror of the generated
`LoadbalanceEntry.serviceArguments` / `LoadbalanceEntry.endpoints` models.

Those models are now generated from the vendored PUBLIC swagger
(`3rdparty/loxilb/api/swagger.yml`, pinned by `.loxilb-version`), which does not
carry the enterprise-only `kv*` / `pd_*` / `chwbl_*` / LLM / mTLS service
arguments nor the `ep_role` / `nixl_port` endpoint fields. This checker fails if
any of them creeps back into a fixture - a regression the schema tests would
also catch, but only while the translator happens to disagree; this check states
the invariant directly and names the offending key.

Stdlib only, no repo imports: it must run in a bare checkout with
`python3 scripts/check_golden_fixture_surface.py`.

Exit 0 when every fixture carries exactly the public surface, 1 otherwise.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "unit" / "schema" / "fixtures"

FIXTURES: tuple[str, ...] = (
    "tcp_rr_l2aap.json",
    "http_rr_l2aap.json",
    "https_passthrough_rr_l2aap.json",
)

#: Public `serviceArguments` keys the forward translator emits for EVERY fixture.
REQUIRED_SERVICE_ARGUMENT_KEYS: frozenset[str] = frozenset(
    {
        "externalIP",
        "monitor",
        "name",
        "port",
        "probeRetries",
        "probeTimeout",
        "probeport",
        "probetype",
        "protocol",
        "sel",
    }
)

#: Public `serviceArguments` keys emitted only when the health monitor supplies an
#: HTTP probe request/response (the `http_rr_l2aap` fixture). Both are defined in the
#: vendored public swagger under `LoadbalanceEntry.serviceArguments`, so they are part
#: of the public surface - they are optional per fixture, not enterprise-only.
OPTIONAL_SERVICE_ARGUMENT_KEYS: frozenset[str] = frozenset({"probereq", "proberesp"})

#: The full set a fixture is ALLOWED to carry. Anything outside it is a leak of a
#: non-public field back into the golden data.
EXPECTED_SERVICE_ARGUMENT_KEYS: frozenset[str] = (
    REQUIRED_SERVICE_ARGUMENT_KEYS | OPTIONAL_SERVICE_ARGUMENT_KEYS
)

#: Public `endpoints[]` keys.
EXPECTED_ENDPOINT_KEYS: frozenset[str] = frozenset(
    {"endpointIP", "targetPort", "weight"}
)

#: Enterprise-only endpoint fields, named explicitly so the failure message is
#: unambiguous when one of them returns.
FORBIDDEN_ENDPOINT_KEYS: frozenset[str] = frozenset({"ep_role", "nixl_port"})


def _check_fixture(path: Path) -> list[str]:
    """Return a list of human-readable problems found in one fixture (empty == clean)."""
    problems: list[str] = []
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)

    transport = data["loxilb_transport"]

    service_arguments = set(transport["serviceArguments"])
    missing = REQUIRED_SERVICE_ARGUMENT_KEYS - service_arguments
    unexpected = service_arguments - EXPECTED_SERVICE_ARGUMENT_KEYS
    if missing:
        problems.append(f"serviceArguments is MISSING required keys: {sorted(missing)}")
    if unexpected:
        problems.append(
            "serviceArguments carries NON-PUBLIC keys "
            f"(absent from the vendored swagger): {sorted(unexpected)}"
        )

    for index, endpoint in enumerate(transport["endpoints"]):
        endpoint_keys = set(endpoint)
        forbidden = endpoint_keys & FORBIDDEN_ENDPOINT_KEYS
        if forbidden:
            problems.append(
                f"endpoints[{index}] carries enterprise-only keys: {sorted(forbidden)}"
            )
        stray = endpoint_keys - EXPECTED_ENDPOINT_KEYS - FORBIDDEN_ENDPOINT_KEYS
        if stray:
            problems.append(
                f"endpoints[{index}] carries unrecognised keys: {sorted(stray)}"
            )
        endpoint_missing = EXPECTED_ENDPOINT_KEYS - endpoint_keys
        if endpoint_missing:
            problems.append(
                f"endpoints[{index}] is MISSING required keys: {sorted(endpoint_missing)}"
            )

    return problems


def main() -> None:
    failed = False
    for name in FIXTURES:
        path = FIXTURES_DIR / name
        if not path.is_file():
            print(f"FAIL {name}: fixture not found at {path}", file=sys.stderr)
            failed = True
            continue

        problems = _check_fixture(path)
        if problems:
            failed = True
            print(f"FAIL {path.relative_to(REPO_ROOT)}", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
        else:
            print(f"OK   {path.relative_to(REPO_ROOT)}")

    if failed:
        print(
            "\nThe golden fixtures must mirror the PUBLIC LoadbalanceEntry surface "
            "generated from 3rdparty/loxilb/api/swagger.yml (Phase 14.6 SWAP-05).\n"
            "Do NOT re-add a key to make a test pass - the translator output is "
            "authoritative.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"\nAll {len(FIXTURES)} golden fixtures carry exactly the public surface.")
    sys.exit(0)


if __name__ == "__main__":
    main()
