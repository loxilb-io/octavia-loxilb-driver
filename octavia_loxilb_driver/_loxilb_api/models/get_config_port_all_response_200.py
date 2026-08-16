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
    from ..models.port_entry import PortEntry


T = TypeVar("T", bound="GetConfigPortAllResponse200")


@_attrs_define
class GetConfigPortAllResponse200:
    """
    Attributes:
        port_attr (Union[Unset, List['PortEntry']]):
    """

    port_attr: Union[Unset, List["PortEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.port_entry import PortEntry

        port_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.port_attr, Unset):
            port_attr = []
            for port_attr_item_data in self.port_attr:
                port_attr_item = port_attr_item_data.to_dict()
                port_attr.append(port_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if port_attr is not UNSET:
            field_dict["portAttr"] = port_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.port_entry import PortEntry

        d = src_dict.copy()
        port_attr = []
        _port_attr = d.pop("portAttr", UNSET)
        for port_attr_item_data in _port_attr or []:
            port_attr_item = PortEntry.from_dict(port_attr_item_data)

            port_attr.append(port_attr_item)

        get_config_port_all_response_200 = cls(
            port_attr=port_attr,
        )

        get_config_port_all_response_200.additional_properties = d
        return get_config_port_all_response_200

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
