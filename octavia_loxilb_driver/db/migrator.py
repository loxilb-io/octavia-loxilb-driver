# octavia_loxilb_driver/db/migrator.py
"""One-shot opt-in JSON -> DB migrator for legacy id_mapping_storage_path (MAP-02)."""

import json
import os
import shutil
from datetime import datetime, timezone
from typing import Any

from oslo_config import cfg
from oslo_log import log as logging

from octavia_loxilb_driver.db import exceptions as db_exc
from octavia_loxilb_driver.db.store import ResourceMappingStore

LOG = logging.getLogger(__name__)
CONF = cfg.CONF


def _utc_ts() -> str:
    """Return a UTC timestamp string suitable for use in filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def migrate_legacy_json_if_present(store: ResourceMappingStore) -> None:
    """Read /var/lib/octavia/loxilb_id_mappings.json (if exists) and insert into DB.

    Called from cmd/loxilb_controller_worker.py:main() AFTER assert_schema_at_head()
    AND BEFORE cotyledon.ServiceManager.run(). Gated by [loxilb] migrate_legacy_mappings.

    Threats mitigated:
      T-02-05: Silent legacy schema mutation — gated by migrate_legacy_mappings=False
               default; post-success rename prevents re-migration on restart (D-45/D-46).
      T-02-06: Partial migration / silent drop — strict pre-pass validation before any
               DB write; corrupt files quarantined + MigrationError raised (D-47).

    CR-W5-02 (REVIEW.md CR-02 Option A): the pre-pass validation and the
    per-record dict construction are MERGED into a single walk over
    ``data.items()`` so bracket access on ``entry[...]`` only happens AFTER
    required_key validation in the SAME iteration. This eliminates the
    implicit contract between the pre-pass guard and a later record-build
    comprehension — any future sentinel or guard change that misses an entry
    shape will route through the (JSONDecodeError, ValueError) quarantine
    handler.

    IN-W5-03: the metadata-or-empty local is computed ONCE per iteration
    and reused for project_id / external_ip / port / protocol lookups,
    eliminating the previous four-times-per-record dict materialization
    (the legacy ``(... or {}).get(...)`` pattern).
    """
    if not CONF.loxilb.migrate_legacy_mappings:
        LOG.debug("migrate_legacy_mappings=False; skipping JSON->DB migration")
        return

    path = CONF.loxilb.id_mapping_storage_path
    if not os.path.exists(path):
        LOG.info("loxilb:No legacy JSON mapping file at %s; no-op", path)
        return

    LOG.info("loxilb:Migrating legacy mappings from %s", path)

    # D-47: strict pre-pass parse + shape validation + quarantine on any failure.
    # NO best-effort partial migration — all-or-nothing.
    #
    # CR-W5-02 (Option A): the pre-pass AND record-build live INSIDE the same
    # try/except (json.JSONDecodeError, ValueError) block — there is no
    # bracket access on raw entry dicts outside the validation guard.
    try:
        with open(path) as f:
            data = json.load(f)
        # CR-04 (Gap C): reject non-dict top-level JSON before data.items().
        # Without this guard, valid JSON whose top-level value is `[]`, `null`,
        # an integer, or a string crashes with AttributeError — not caught by
        # the (JSONDecodeError, ValueError) handler below — and the file is
        # NOT quarantined. Converting to ValueError routes through D-47 logic.
        if not isinstance(data, dict):
            raise ValueError(
                f"top-level JSON must be a dict, got {type(data).__name__}"
            )
        # CR-W5-02 + IN-W5-03: single merged walk — pre-pass validation AND
        # record construction in the SAME iteration. Bracket access on
        # entry["loxilb_id"] / entry["resource_type"] inside the record
        # builder below is provably safe because required_key validation
        # raised ValueError for any missing/non-string/empty case earlier in
        # the same loop body.
        validated: list[dict[str, Any]] = []
        for octavia_id, entry in data.items():
            if octavia_id == "_storage_path":
                continue  # sentinel from mapper.py — skip, not a record
            if not isinstance(entry, dict):
                raise ValueError(
                    f"entry for {octavia_id} is not a dict: {entry!r}"
                )
            for required_key in ("loxilb_id", "resource_type"):
                if required_key not in entry:
                    raise ValueError(
                        f"entry for {octavia_id} missing required key "
                        f"{required_key!r}"
                    )
                # WR-NEW-02 (Anti-Patterns table): pre-pass had only
                # dict-shape validation; non-string loxilb_id / resource_type
                # still reached the DB and either crashed there or produced
                # rows that broke the reverse translator. Tighten to require
                # isinstance(str) AND non-empty .strip() for both keys.
                if not isinstance(entry[required_key], str):
                    raise ValueError(
                        f"entry for {octavia_id} key {required_key!r} must "
                        f"be a string, got "
                        f"{type(entry[required_key]).__name__}"
                    )
                if not entry[required_key].strip():
                    raise ValueError(
                        f"entry for {octavia_id} key {required_key!r} must "
                        f"be a non-empty string"
                    )
            # WR-NEW-02: metadata must be a dict (or absent / null). Without
            # this guard, a non-dict metadata value reaches the migration
            # loop and crashes ``meta.get(...)`` with AttributeError — not
            # caught by the (JSONDecodeError, ValueError) handler below.
            meta = entry.get("metadata", {})
            if meta is not None and not isinstance(meta, dict):
                raise ValueError(
                    f"entry for {octavia_id} metadata must be a dict or "
                    f"null, got {type(meta).__name__}"
                )

            # CR-W5-02 (Option A): build the validated record INSIDE the
            # same iteration that validated the keys. Bracket access on
            # entry["loxilb_id"] / entry["resource_type"] is now provably
            # safe because the required_key validation above raised
            # ValueError for any missing/non-string/empty case BEFORE
            # reaching this line. No distant coupling.
            #
            # IN-W5-03: ``meta_or_empty`` is computed ONCE per iteration
            # and reused for project_id / external_ip / port / protocol
            # lookups, eliminating the previous four-times-per-record
            # ``(... or {}).get(...)`` materialization.
            meta_or_empty = meta if meta is not None else {}
            validated.append(
                {
                    "octavia_id": octavia_id,
                    "project_id": meta_or_empty.get(
                        "project_id", "unknown"
                    ),
                    "octavia_resource_type": entry["resource_type"],
                    "service_name": entry["loxilb_id"],
                    "vip": meta_or_empty.get("external_ip"),
                    "port": meta_or_empty.get("port"),
                    # legacy JSON had no original Octavia protocol record
                    "original_protocol": None,
                    "loxilb_collapsed_protocol": meta_or_empty.get(
                        "protocol"
                    ),
                }
            )
    except (json.JSONDecodeError, ValueError) as e:
        corrupt = f"{path}.corrupt-{_utc_ts()}.json.bak"
        shutil.copy2(path, corrupt)
        LOG.error(
            "loxilb:Corrupt legacy mapping file %s quarantined to %s: %s",
            path,
            corrupt,
            e,
        )
        raise db_exc.MigrationError(
            f"Legacy JSON mapping file {path} failed validation: {e}. "
            f"Copy preserved at {corrupt}. Operator must inspect and rerun."
        ) from e

    # WR-HOLDOVER-01 (02-VERIFICATION Anti-Patterns): the previous per-row
    # ``store.insert_legacy_mapping`` loop committed each row individually,
    # so a mid-loop failure left N rows committed and the source file NOT
    # renamed — on rerun the operator hit duplicate-PK errors for the
    # already-inserted rows and was stuck. Switch to a single-transaction
    # bulk insert so the batch is all-or-nothing: either every row commits
    # (and we rename the source) or every row rolls back (and we raise
    # MigrationError without renaming).
    try:
        count = store.insert_legacy_mappings_atomic(validated)
    except Exception as e:
        LOG.error(
            "loxilb:Bulk insert failed mid-batch; rolling back %d records: %s",
            len(validated),
            e,
        )
        # Do NOT rename the source on failure — operator must inspect and rerun.
        raise db_exc.MigrationError(
            f"Bulk insert failed; full batch rolled back: {e}"
        ) from e

    # D-46: rename source file on success — subsequent restarts are no-ops
    renamed = f"{path}.migrated-{_utc_ts()}.json.bak"
    os.rename(path, renamed)
    LOG.info(
        "loxilb:Migrated %d legacy mappings; source renamed to %s", count, renamed
    )
