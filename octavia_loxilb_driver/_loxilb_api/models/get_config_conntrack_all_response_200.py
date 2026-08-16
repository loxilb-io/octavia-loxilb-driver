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
    from ..models.conntrack_entry import ConntrackEntry


T = TypeVar("T", bound="GetConfigConntrackAllResponse200")


@_attrs_define
class GetConfigConntrackAllResponse200:
    """
    Attributes:
        ct_attr (Union[Unset, List['ConntrackEntry']]):
    """

    ct_attr: Union[Unset, List["ConntrackEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.conntrack_entry import ConntrackEntry

        ct_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.ct_attr, Unset):
            ct_attr = []
            for ct_attr_item_data in self.ct_attr:
                ct_attr_item = ct_attr_item_data.to_dict()
                ct_attr.append(ct_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if ct_attr is not UNSET:
            field_dict["ctAttr"] = ct_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.conntrack_entry import ConntrackEntry

        d = src_dict.copy()
        ct_attr = []
        _ct_attr = d.pop("ctAttr", UNSET)
        for ct_attr_item_data in _ct_attr or []:
            ct_attr_item = ConntrackEntry.from_dict(ct_attr_item_data)

            ct_attr.append(ct_attr_item)

        get_config_conntrack_all_response_200 = cls(
            ct_attr=ct_attr,
        )

        get_config_conntrack_all_response_200.additional_properties = d
        return get_config_conntrack_all_response_200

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
