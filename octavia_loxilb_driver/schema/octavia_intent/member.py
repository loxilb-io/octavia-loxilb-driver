# octavia_loxilb_driver/schema/octavia_intent/member.py

"""Octavia-side Member intent. Frozen, strict, extra=ignore."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress

from octavia_loxilb_driver.schema.octavia_intent._adapter import (
    merge_update,
    normalize,
)


class Member(BaseModel):
    """Octavia pool member (backend endpoint).

    GATE notes (translator-side, D-38):
      - ``backup=True`` raises ``UnsupportedOptionError`` (case 4).
      - ``monitor_address`` set and not equal to ``address`` raises (case 5).
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
        from_attributes=True,
    )

    @classmethod
    def from_octavia(cls, obj: Any) -> "Member":
        """Build from an octavia-lib data-model object (or clean dict)."""
        return cls.model_validate(normalize("Member", obj))

    @classmethod
    def from_octavia_update(cls, old_obj: Any, new_obj: Any) -> "Member":
        """Build the resulting intent for an UPDATE (bug #32): overlay the new
        object's set fields onto the old full object so unchanged required
        fields are present."""
        return cls.model_validate(merge_update("Member", old_obj, new_obj))

    id: str
    project_id: str
    pool_id: str
    address: IPvAnyAddress
    protocol_port: int = Field(ge=1, le=65535)
    weight: int = Field(default=1, ge=0, le=256)
    admin_state_up: bool = True
    backup: bool = False
    monitor_address: IPvAnyAddress | None = None
    monitor_port: int | None = Field(default=None, ge=1, le=65535)
    subnet_id: str | None = None
