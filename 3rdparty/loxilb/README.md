# Vendored public LoxiLB API specification

This directory carries exactly ONE upstream file, committed verbatim.

| Field | Value |
|---|---|
| Upstream repository | https://github.com/loxilb-io/loxilb |
| Tag | `v0.9.8.8` (published 2026-08-07) |
| Commit | `1201600d4f171607ee98dbfed627740b88acddc5` |
| Annotated tag object | `0f9ef1edceb4f2a8fe05bb77f55ce258c8a8ef66` |
| Vendored file | `api/swagger.yml` |
| Git blob | `1ef313fad0a4bb2b50eb2304865b98554d542bdb` |
| Size | 160604 bytes / 5628 lines |
| sha256 | `45e9f0a95af07e6f6e0cf5f61e35656c09a450c04f2d36289c8debe7772dc21f` |
| License | Apache-2.0 (`# Copyright (c) 2022 NetLOX Inc`, header lines 1-13 of the file) |

## Verbatim policy

The file is byte-identical to upstream and must stay that way. **Do not edit its header or any of
its bytes** — byte-identity is what makes a future upstream diff verifiable, and it is what lets the
integrity record above be re-checked by anyone at any time:

```bash
shasum -a 256 3rdparty/loxilb/api/swagger.yml
# 45e9f0a95af07e6f6e0cf5f61e35656c09a450c04f2d36289c8debe7772dc21f

git hash-object 3rdparty/loxilb/api/swagger.yml
# 1ef313fad0a4bb2b50eb2304865b98554d542bdb  == the upstream blob SHA above
```

The `git hash-object` check is the stronger of the two: it reproduces upstream's own object name, so
a match proves the vendored bytes are the same object git serves at `loxilb-io/loxilb@v0.9.8.8`.

## What consumes it

`make codegen` (see `LOXILB_SWAGGER` in the repository-root `Makefile`) converts this file to
`build/codegen/openapi-v3.yml` (swagger 2.0 → OpenAPI 3.0, via `swagger2openapi`) and then to the
committed typed client under `octavia_loxilb_driver/_loxilb_api/` (via `openapi-python-client`).
`make codegen-check` is the drift gate: a pure `git diff --exit-code` over both artifacts.

Because the input is vendored, the whole codegen path requires **no network access and no
private-repository access**. A clean checkout has everything it needs.

## Only this one file is vendored

Other upstream paths cited from the driver source — `cicd/common.sh`,
`cicd/ha1/keepalived_config/`, `pkg/loxinet/*.go` — are **NOT** present in this repository. Citations
to them name the **upstream repository**, not a local path; do not read them as
`3rdparty/loxilb/<path>`. The eBPF datapath is not even in the same repository: it lives in
`loxilb-io/loxilb-ebpf`, which upstream consumes as a submodule.

## Why `v0.9.8.8`

The `api/swagger.yml` blob is byte-identical at `v0.9.8.6`, `v0.9.8.7`, `v0.9.8.8` and `main`, so the
pin is a **provenance record rather than a codegen-output choice** — any of those tags would produce
the same generated client.

`v0.9.8.8` is nonetheless the correct pin: upstream commit `24a87105` (2026-08-06, "Stamp release
version into the binary from the git tag") made it the first tag whose binary reports its own
version truthfully. A `v0.9.8.7` binary still reports `0.9.8.6-beta`.

Note the shape difference between the tag and the runtime version string: upstream's Makefile strips
the leading `v` (`override VERSION:=$(patsubst v%,%,$(VERSION))`), so a build of tag `v0.9.8.8`
answers `GET /netlox/v1/version` with `0.9.8.8`. The tag lives in `.loxilb-version`; the runtime
strings live in `octavia_loxilb_driver.common.constants.SUPPORTED_LOXILB_VERSIONS`. They are
different records and are not interchangeable.

## Bump procedure

1. Edit `.loxilb-version` to the new upstream tag.
2. Re-download at that tag, without touching a byte:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/loxilb-io/loxilb/<TAG>/api/swagger.yml \
     -o 3rdparty/loxilb/api/swagger.yml
   ```
3. Update this file's table — commit SHA, annotated tag object, blob SHA, size, line count, sha256.
4. Update the root `NOTICE` entry (tag + commit).
5. Run `make codegen` and commit the regenerated artifacts.
6. Confirm `make codegen-check` exits 0.
