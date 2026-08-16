# octavia_loxilb_driver/schema/octavia_intent/listener.py

"""Octavia-side Listener intent. Frozen, strict, extra=ignore."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from octavia_loxilb_driver.schema.octavia_intent._adapter import (
    merge_update,
    normalize,
)
from octavia_loxilb_driver.schema.octavia_intent.pool import Pool

ListenerProtocol = Literal[
    "TCP", "UDP", "HTTP", "HTTPS", "TERMINATED_HTTPS", "PROXY", "PROXYV2"
]


class Listener(BaseModel):
    """Octavia-side Listener intent.

    NOTE: ``frozen=True`` does not imply hashable because container fields
    (``insert_headers``, ``l7policies``) are mutable types (``dict`` / ``list``).
    See PRDOC RESEARCH Pitfall 6 — Phase 2 chose option (a): tolerate
    non-hashable on this model, no consumer relies on hashing.

    GATE notes (translator-side, D-38):
      - ``insert_headers`` non-empty raises ``UnsupportedOptionError`` (case 6).
      - ``l7policies`` non-empty raises (case 7).
      - ``protocol == 'TERMINATED_HTTPS'`` with ``default_tls_container_ref``
        set raises (case 8).
      - ``connection_limit`` set to anything other than ``-1`` raises
        (case 9b — GAP-LX-006, GAP-LX-026).
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
        from_attributes=True,
    )

    @classmethod
    def from_octavia(cls, obj: Any) -> "Listener":
        """Build from an octavia-lib data-model object (or clean dict)."""
        return cls.model_validate(normalize("Listener", obj))

    @classmethod
    def from_octavia_update(cls, old_obj: Any, new_obj: Any) -> "Listener":
        """Build the resulting intent for an UPDATE (bug #32): overlay the new
        object's set fields onto the old full object so unchanged required
        fields are present."""
        return cls.model_validate(merge_update("Listener", old_obj, new_obj))

    id: str
    project_id: str
    # Parent LB FK — supplied by octavia-lib's Listener data model and carried
    # through ``normalize`` (kept via extra="ignore" superset). The worker uses
    # it for the per-LB serialization lock (bug #12). Optional so clean-dict
    # callers / DB-replay paths that omit it still validate.
    loadbalancer_id: str | None = None
    protocol: ListenerProtocol
    protocol_port: int = Field(ge=1, le=65535)
    connection_limit: int = Field(default=-1, ge=-1)
    admin_state_up: bool = True
    default_pool: Pool | None = None
    default_tls_container_ref: str | None = None
    insert_headers: dict = Field(default_factory=dict)
    l7policies: list[dict] = Field(default_factory=list)
