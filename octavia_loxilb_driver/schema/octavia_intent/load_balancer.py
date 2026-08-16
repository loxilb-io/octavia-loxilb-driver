# octavia_loxilb_driver/schema/octavia_intent/load_balancer.py

"""Octavia-side LoadBalancer intent. Frozen, strict, extra=ignore."""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress

from octavia_loxilb_driver.schema.octavia_intent._adapter import (
    merge_update,
    normalize,
)
from octavia_loxilb_driver.schema.octavia_intent.listener import Listener


class LoadBalancer(BaseModel):
    """Octavia LoadBalancer — the top-level intent passed to the provider driver.

    GATE notes (translator-side, D-38): ``admin_state_up=False`` raises
    ``UnsupportedOptionError`` (case 9a — GAP-LX-022). The intent layer
    accepts both values per D-36 (intent models encode shape, not policy).
    """

    model_config = ConfigDict(
        frozen=True,
        strict=True,
        extra="ignore",
        from_attributes=True,
    )

    @classmethod
    def from_octavia(cls, obj: Any) -> "LoadBalancer":
        """Build from an octavia-lib data-model object (or clean dict).

        octavia-lib passes ``loadbalancer_id`` (not ``id``) and an Unset sentinel
        for unprovided optionals; normalize() reconciles that to intent kwargs
        (live-confirmed 2026-06-01).
        """
        return cls.model_validate(normalize("LoadBalancer", obj))

    @classmethod
    def from_octavia_update(cls, old_obj: Any, new_obj: Any) -> "LoadBalancer":
        """Build the resulting intent for an UPDATE (bug #32): overlay the new
        object's set fields onto the old full object so unchanged required
        fields are present."""
        return cls.model_validate(merge_update("LoadBalancer", old_obj, new_obj))

    id: str
    name: str | None = None
    description: str | None = None
    project_id: str
    vip_address: IPvAnyAddress
    vip_port_id: str | None = None
    vip_subnet_id: str | None = None
    vip_network_id: str | None = None
    admin_state_up: bool = True
    flavor_id: str | None = None
    availability_zone: str | None = None
    additional_vips: list[dict] = Field(default_factory=list)
    listeners: list[Listener] = Field(default_factory=list)
