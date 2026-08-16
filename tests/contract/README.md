# Offline LoxiLB version contract layer (MATRIX-02 / D-08)

This directory validates that the per-version adapter factory shipped in Plan
06-01 (`octavia_loxilb_driver/api/version_adapters.py`) produces the **correct
adapter for all three supported LoxiLB builds** — using **recorded fixtures
only, with no live LoxiLB stack and zero c5.metal cost**.

Per **D-01**, only the *primary* LoxiLB version runs against the live 8-combo
tempest matrix. The *second* version is validated **exclusively** by this
offline contract layer — so these tests are the authoritative gate for the
second version.

## Layout

```
tests/contract/
  version-tags.yaml              # the version PARAMETER + the single swap point (D-06)
  fixtures/
    OSS/capability.json          # recorded GET /version response, PUBLIC loxilb-io/loxilb
    PRIMARY/capability.json      # recorded GET /version response, primary version
    SECOND/capability.json       # recorded GET /version response, second version
  test_version_contracts.py      # contract tests: drive the factory from each fixture
  README.md                      # this file
```

## The three fixture directories

| Fixture | Build | Recorded? | Reached by |
|---|---|---|---|
| `OSS` | **public** `loxilb-io/loxilb` v0.9.8.8 | **YES — real** | auto-discovery, and the `/version`-unavailable probe fallback |
| `PRIMARY` | enterprise (`v6.0`) | no — **D-06 placeholder** | an explicit `[loxilb] api_version = v6.0` pin only |
| `SECOND` | enterprise (`v5.9`) | no — **D-06 placeholder** | an explicit `[loxilb] api_version = v5.9` pin only |

**`OSS` is the real one.** Its body is the operator's in-tree live record
(`docs/LOXILB-VM-IMAGES.md`, "Verified boot"), and Phase 14.6 SWAP-06 uses it as
the **offline proof** that the shipped driver accepts the *published* LoxiLB with
no operator pin. Note the version string carries **no leading `v`** — upstream's
Makefile strips it when stamping the binary
(`override VERSION:=$(patsubst v%,%,$(VERSION))`), so the runtime string is
`0.9.8.8` while the *git tag* in `version-tags.yaml` is `v0.9.8.8`. The allowlist
lookup is an exact, unnormalized dict-key match, so the two must not be conflated.

`PRIMARY`/`SECOND` remain **D-06 placeholders**: no build has ever reported
`v6.0` or `v5.9`. They are documented in
`octavia_loxilb_driver/common/constants.py` as **pin-only sentinels** that keep
the `[loxilb] api_version` escape hatch working against builds whose version
string is not in the public allowlist. Their adapters keep the wider enterprise `sel` 7-10 /
`mode` 6 surface, which is **absent** from the vendored public swagger and so can
no longer be re-derived from it.

## What the fixtures are

Each `fixtures/<VERSION>/capability.json` is a **recorded `GET /version`
response** from a real LoxiLB build of that version. The endpoint is
`LOXILB_VERSION_PATH` = `/netlox/v1/version` and the response shape is the
vendored-swagger `VersionGetEntry`:

```json
{ "version": "<version-string>", "buildInfo": "<build string>" }
```

(Source of truth: the vendored public swagger `3rdparty/loxilb/api/swagger.yml`,
definitions key `VersionGetEntry`. The line anchor this citation previously
carried was wrong even against the old enterprise swagger — it landed inside
`BfdEntry`'s `properties`, not at `VersionGetEntry`. Phase 14.6 D-10: cite the
key, never a line. Note this is `{version, buildInfo}` — **not** the `{build, url}` shape
stated in `06-RESEARCH.md`, which 06-01 corrected.)

The factory only reads the `version` field; it maps that string through
`constants.SUPPORTED_LOXILB_VERSIONS` (the allowlist, T-06-01) to an internal
version key, then `get_version_adapter(key)` returns the per-version adapter.

**Security (T-06-04):** fixtures contain only version/capability data. No
sensitive values (no auth material, no endpoints, no PATs) may ever be
committed here. An acceptance grep gate enforces this.

## How to (re-)record a fixture

The `OSS` fixture is **real** (recorded from a public v0.9.8.8 build). The
`PRIMARY`/`SECOND` fixtures are still **PLACEHOLDERS** pending decision **D-06**
(the two concrete enterprise version tags are blocked on the LoxiLB team). When
the real tags land:

1. Update `version-tags.yaml` (top-level `confirmed: true`, real `tag` + resolved
   `@sha256` `digest` for each version) — this file is the single swap point.
2. Start the confirmed LoxiLB build locally (or point at a reachable endpoint):

   ```bash
   curl -s http://<loxilb-endpoint>:11111/netlox/v1/version
   ```

   `/version` requires no auth (`security: []` in swagger).
3. Save the JSON body verbatim to `fixtures/<VERSION>/capability.json`, keeping
   only `version` + `buildInfo` (strip any extraneous fields; never add
   sensitive values). Keep the leading `_comment` describing the recording.
4. Run the contract tests (below) — they must stay green.
5. Re-record BOTH versions before MATRIX-02 is declared final-green.

## Running the contract tests (offline)

```bash
# Just the contract layer:
python -m pytest tests/contract/ -q

# By marker (contract tests are marked `contract`):
python -m pytest -m contract -q

# Exclude from a unit run:
python -m pytest -m "not contract" -q
```

These tests perform **no network I/O** — they read the recorded fixtures off
disk and drive the in-process factory.

## The `version-tags.yaml` swap point

`version-tags.yaml` is the one place the three concrete version tags live. The
contract layer reads `version_key` + `fixture` per version from it; downstream
matrix config (Plans 06-03 / 06-05) pins the container by the immutable
`@sha256` `digest` (T-06-05), never the mutable `tag`. Until D-06 confirms the
enterprise tags, the top-level `confirmed: false` and the empty `digest: ""`
fields flag the placeholder state; the `oss` slot carries its own
`confirmed: true` because its tag and fixture are both real.

`test_asserted_keys_match_version_tags_yaml` couples this file to
`octavia_loxilb_driver/common/constants.py` for **all three** slots — it is a
**fourth carrier** of the version identity (after `constants.py`, the
`capability.json` fixtures and the deployment automation that writes the pin), so
a change to one without the others is a test failure rather than a silent drift.
