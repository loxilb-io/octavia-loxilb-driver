# octavia_loxilb_driver/schema/octavia_intent/pool.py

"""Octavia-side Pool intent. Frozen, strict, extra=ignore."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from octavia_loxilb_driver.schema.octavia_intent._adapter import (
    merge_update,
    normalize,
)
from octavia_loxilb_driver.schema.octavia_intent.health_monitor import HealthMonitor
from octavia_loxilb_driver.schema.octavia_intent.member import Member
from octavia_loxilb_driver.schema.octavia_intent.session_persistence import (
    SessionPersistence,
)

PoolProtocol = Literal["TCP", "UDP", "HTTP", "HTTPS", "PROXY", "PROXYV2"]
PoolAlgorithm = Literal[
    "ROUND_ROBIN", "LEAST_CONNECTIONS", "SOURCE_IP", "SOURCE_IP_PORT"
]


class Pool(BaseModel):
    """Octavia backend pool — the set of members behind a listener.

    GATE notes (translator-side, D-38): session-persistence type
    ``HTTP_COOKIE`` / ``APP_COOKIE`` raises ``UnsupportedOptionError``
    (cases 1, 2) — checked via the nested ``SessionPersistence.type``.
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
        from_attributes=True,
    )

    @classmethod
    def from_octavia(cls, obj: Any) -> "Pool":
        """Build from an octavia-lib data-model object (or clean dict)."""
        return cls.model_validate(normalize("Pool", obj))

    @classmethod
    def from_octavia_update(cls, old_obj: Any, new_obj: Any) -> "Pool":
        """Build the resulting intent for an UPDATE (bug #32): overlay the new
        object's set fields onto the old full object so unchanged required
        fields are present."""
        return cls.model_validate(merge_update("Pool", old_obj, new_obj))

    id: str
    name: str | None = None
    project_id: str
    # Parent LB FK — supplied by octavia-lib's Pool data model and carried
    # through ``normalize`` (kept via extra="ignore" superset). The worker uses
    # it for the per-LB serialization lock (bug #12). Optional so clean-dict
    # callers / DB-replay paths that omit it still validate.
    loadbalancer_id: str | None = None
    protocol: PoolProtocol
    lb_algorithm: PoolAlgorithm
    admin_state_up: bool = True
    session_persistence: SessionPersistence | None = None
    members: list[Member] = Field(default_factory=list)
    healthmonitor: HealthMonitor | None = None
