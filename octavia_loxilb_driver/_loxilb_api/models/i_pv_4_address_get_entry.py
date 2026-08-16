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

T = TypeVar("T", bound="IPv4AddressGetEntry")


@_attrs_define
class IPv4AddressGetEntry:
    """
    Attributes:
        sync (int): Sync - sync state
        dev (Union[Unset, str]): Name of the interface device to which you want to modify the IP address
        ip_address (Union[Unset, List[str]]):
    """

    sync: int
    dev: Union[Unset, str] = UNSET
    ip_address: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        sync = self.sync

        dev = self.dev

        ip_address: Union[Unset, List[str]] = UNSET
        if not isinstance(self.ip_address, Unset):
            ip_address = self.ip_address

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "sync": sync,
            }
        )
        if dev is not UNSET:
            field_dict["dev"] = dev
        if ip_address is not UNSET:
            field_dict["ipAddress"] = ip_address

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        sync = d.pop("sync")

        dev = d.pop("dev", UNSET)

        ip_address = cast(List[str], d.pop("ipAddress", UNSET))

        i_pv_4_address_get_entry = cls(
            sync=sync,
            dev=dev,
            ip_address=ip_address,
        )

        i_pv_4_address_get_entry.additional_properties = d
        return i_pv_4_address_get_entry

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
