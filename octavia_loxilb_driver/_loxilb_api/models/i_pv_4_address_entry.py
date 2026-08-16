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

T = TypeVar("T", bound="IPv4AddressEntry")


@_attrs_define
class IPv4AddressEntry:
    """
    Attributes:
        dev (str): Name of the interface device to which you want to modify the IP address
        ip_address (str): IP address to modify.
    """

    dev: str
    ip_address: str
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        dev = self.dev

        ip_address = self.ip_address

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "dev": dev,
                "ipAddress": ip_address,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        dev = d.pop("dev")

        ip_address = d.pop("ipAddress")

        i_pv_4_address_entry = cls(
            dev=dev,
            ip_address=ip_address,
        )

        i_pv_4_address_entry.additional_properties = d
        return i_pv_4_address_entry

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
