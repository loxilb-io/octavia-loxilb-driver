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
    from ..models.firewall_entry import FirewallEntry


T = TypeVar("T", bound="GetConfigFirewallAllResponse200")


@_attrs_define
class GetConfigFirewallAllResponse200:
    """
    Attributes:
        fw_attr (Union[Unset, List['FirewallEntry']]):
    """

    fw_attr: Union[Unset, List["FirewallEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.firewall_entry import FirewallEntry

        fw_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.fw_attr, Unset):
            fw_attr = []
            for fw_attr_item_data in self.fw_attr:
                fw_attr_item = fw_attr_item_data.to_dict()
                fw_attr.append(fw_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if fw_attr is not UNSET:
            field_dict["fwAttr"] = fw_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.firewall_entry import FirewallEntry

        d = src_dict.copy()
        fw_attr = []
        _fw_attr = d.pop("fwAttr", UNSET)
        for fw_attr_item_data in _fw_attr or []:
            fw_attr_item = FirewallEntry.from_dict(fw_attr_item_data)

            fw_attr.append(fw_attr_item)

        get_config_firewall_all_response_200 = cls(
            fw_attr=fw_attr,
        )

        get_config_firewall_all_response_200.additional_properties = d
        return get_config_firewall_all_response_200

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
