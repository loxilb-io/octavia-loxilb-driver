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

T = TypeVar("T", bound="NeighborEntry")


@_attrs_define
class NeighborEntry:
    """
    Attributes:
        ip_address (str): IP address to neighbor
        dev (str): Name of the interface device to which you want to add neighbor
        mac_address (str): MAC address to neighbor
    """

    ip_address: str
    dev: str
    mac_address: str
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ip_address = self.ip_address

        dev = self.dev

        mac_address = self.mac_address

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ipAddress": ip_address,
                "dev": dev,
                "macAddress": mac_address,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ip_address = d.pop("ipAddress")

        dev = d.pop("dev")

        mac_address = d.pop("macAddress")

        neighbor_entry = cls(
            ip_address=ip_address,
            dev=dev,
            mac_address=mac_address,
        )

        neighbor_entry.additional_properties = d
        return neighbor_entry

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
