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
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="VxlanEntry")


@_attrs_define
class VxlanEntry:
    """
    Attributes:
        vxlan_name (str):
        ep_intf (str):
        vxlan_id (int):
        peer_ip (List[str]):
    """

    vxlan_name: str
    ep_intf: str
    vxlan_id: int
    peer_ip: List[str]
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        vxlan_name = self.vxlan_name

        ep_intf = self.ep_intf

        vxlan_id = self.vxlan_id

        peer_ip = self.peer_ip

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "vxlanName": vxlan_name,
                "epIntf": ep_intf,
                "vxlanID": vxlan_id,
                "peerIP": peer_ip,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        vxlan_name = d.pop("vxlanName")

        ep_intf = d.pop("epIntf")

        vxlan_id = d.pop("vxlanID")

        peer_ip = cast(List[str], d.pop("peerIP"))

        vxlan_entry = cls(
            vxlan_name=vxlan_name,
            ep_intf=ep_intf,
            vxlan_id=vxlan_id,
            peer_ip=peer_ip,
        )

        vxlan_entry.additional_properties = d
        return vxlan_entry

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
