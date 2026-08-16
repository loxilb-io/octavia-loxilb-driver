# octavia_loxilb_driver/schema/octavia_intent/health_monitor.py

"""Octavia-side HealthMonitor intent. Frozen, strict, extra=ignore."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from octavia_loxilb_driver.schema.octavia_intent._adapter import (
    merge_update,
    normalize,
)

HealthMonitorType = Literal[
    "HTTP", "HTTPS", "TCP", "UDP_CONNECT", "PING", "TLS-HELLO", "SCTP"
]
HttpMethod = Literal[
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "DELETE",
    "TRACE",
    "OPTIONS",
    "CONNECT",
    "PATCH",
]


class HealthMonitor(BaseModel):
    """Octavia health monitor configuration attached to a Pool.

    GATE notes (translator-side, D-38):
      - ``expected_codes`` containing multiple values raises ``UnsupportedOptionError``
        (case 3) — the multi-value parse lives in the translator gate, not here.
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
        from_attributes=True,
    )

    @classmethod
    def from_octavia(cls, obj: Any) -> "HealthMonitor":
        """Build from an octavia-lib data-model object (or clean dict)."""
        return cls.model_validate(normalize("HealthMonitor", obj))

    @classmethod
    def from_octavia_update(cls, old_obj: Any, new_obj: Any) -> "HealthMonitor":
        """Build the resulting intent for an UPDATE (bug #32).

        octavia-lib's update object carries only the changed fields, so
        validating it alone fails 'Field required' on unchanged required fields.
        Overlay the new object's set fields onto the old full object.
        """
        return cls.model_validate(merge_update("HealthMonitor", old_obj, new_obj))

    id: str
    project_id: str
    pool_id: str
    type: HealthMonitorType
    delay: int = Field(ge=1)
    timeout: int = Field(ge=1)
    max_retries: int = Field(ge=1, le=10)
    max_retries_down: int = Field(default=3, ge=1, le=10)
    admin_state_up: bool = True
    expected_codes: str = "200"
    http_method: HttpMethod | None = None
    url_path: str | None = None
    domain_name: str | None = None
