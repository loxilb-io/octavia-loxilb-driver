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
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar("T", bound="LoadbalanceEntrySecondaryIPsItem")


@_attrs_define
class LoadbalanceEntrySecondaryIPsItem:
    """
    Attributes:
        secondary_ip (Union[Unset, str]): IP address for secondary access
    """

    secondary_ip: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        secondary_ip = self.secondary_ip

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if secondary_ip is not UNSET:
            field_dict["secondaryIP"] = secondary_ip

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        secondary_ip = d.pop("secondaryIP", UNSET)

        loadbalance_entry_secondary_i_ps_item = cls(
            secondary_ip=secondary_ip,
        )

        loadbalance_entry_secondary_i_ps_item.additional_properties = d
        return loadbalance_entry_secondary_i_ps_item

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
