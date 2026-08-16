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
    from ..models.vlan_get_entry import VlanGetEntry


T = TypeVar("T", bound="GetConfigVlanAllResponse200")


@_attrs_define
class GetConfigVlanAllResponse200:
    """
    Attributes:
        vlan_attr (Union[Unset, List['VlanGetEntry']]):
    """

    vlan_attr: Union[Unset, List["VlanGetEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.vlan_get_entry import VlanGetEntry

        vlan_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.vlan_attr, Unset):
            vlan_attr = []
            for vlan_attr_item_data in self.vlan_attr:
                vlan_attr_item = vlan_attr_item_data.to_dict()
                vlan_attr.append(vlan_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if vlan_attr is not UNSET:
            field_dict["vlanAttr"] = vlan_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.vlan_get_entry import VlanGetEntry

        d = src_dict.copy()
        vlan_attr = []
        _vlan_attr = d.pop("vlanAttr", UNSET)
        for vlan_attr_item_data in _vlan_attr or []:
            vlan_attr_item = VlanGetEntry.from_dict(vlan_attr_item_data)

            vlan_attr.append(vlan_attr_item)

        get_config_vlan_all_response_200 = cls(
            vlan_attr=vlan_attr,
        )

        get_config_vlan_all_response_200.additional_properties = d
        return get_config_vlan_all_response_200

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
