from typing import (
    TYPE_CHECKING,
    Any,
    BinaryIO,
    Dict,
    List,
    Optional,
    TextIO,
    Tuple,
    Type,
    TypeVar,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="VxlanBridgeEntry")


@_attrs_define
class VxlanBridgeEntry:
    """
    Attributes:
        ep_intf (str):
        vxlan_id (int):
    """

    ep_intf: str
    vxlan_id: int
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ep_intf = self.ep_intf

        vxlan_id = self.vxlan_id

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "epIntf": ep_intf,
                "vxlanID": vxlan_id,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ep_intf = d.pop("epIntf")

        vxlan_id = d.pop("vxlanID")

        vxlan_bridge_entry = cls(
            ep_intf=ep_intf,
            vxlan_id=vxlan_id,
        )

        vxlan_bridge_entry.additional_properties = d
        return vxlan_bridge_entry

    @property
    def additional_keys(self) -> List[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
