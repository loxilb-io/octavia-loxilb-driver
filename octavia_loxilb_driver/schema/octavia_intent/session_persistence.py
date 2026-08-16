# octavia_loxilb_driver/schema/octavia_intent/session_persistence.py

"""Octavia-side SessionPersistence intent. Frozen, strict, extra=forbid."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SessionPersistenceType = Literal["SOURCE_IP", "HTTP_COOKIE", "APP_COOKIE"]


class SessionPersistence(BaseModel):
    """Octavia session-persistence configuration attached to a Pool.

    Only ``SOURCE_IP`` is honored by LoxiLB; ``HTTP_COOKIE`` and ``APP_COOKIE``
    are gated as ``UnsupportedOptionError`` by the translator gate (D-38 cases
    1 and 2) — the intent layer accepts all three Literal values per D-36
    (intent models encode shape, not policy).
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="forbid",
        from_attributes=True,
    )

    type: SessionPersistenceType
    cookie_name: str | None = None
    persistence_timeout: int | None = Field(default=None, ge=1)
    persistence_granularity: str | None = None
