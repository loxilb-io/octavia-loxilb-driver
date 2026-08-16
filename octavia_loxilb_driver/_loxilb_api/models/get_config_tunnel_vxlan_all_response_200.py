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
    Union,
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.vxlan_entry import VxlanEntry


T = TypeVar("T", bound="GetConfigTunnelVxlanAllResponse200")


@_attrs_define
class GetConfigTunnelVxlanAllResponse200:
    """
    Attributes:
        vxlan_attr (Union[Unset, List['VxlanEntry']]):
    """

    vxlan_attr: Union[Unset, List["VxlanEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.vxlan_entry import VxlanEntry

        vxlan_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.vxlan_attr, Unset):
            vxlan_attr = []
            for vxlan_attr_item_data in self.vxlan_attr:
                vxlan_attr_item = vxlan_attr_item_data.to_dict()
                vxlan_attr.append(vxlan_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if vxlan_attr is not UNSET:
            field_dict["vxlanAttr"] = vxlan_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.vxlan_entry import VxlanEntry

        d = src_dict.copy()
        vxlan_attr = []
        _vxlan_attr = d.pop("vxlanAttr", UNSET)
        for vxlan_attr_item_data in _vxlan_attr or []:
            vxlan_attr_item = VxlanEntry.from_dict(vxlan_attr_item_data)

            vxlan_attr.append(vxlan_attr_item)

        get_config_tunnel_vxlan_all_response_200 = cls(
            vxlan_attr=vxlan_attr,
        )

        get_config_tunnel_vxlan_all_response_200.additional_properties = d
        return get_config_tunnel_vxlan_all_response_200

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
