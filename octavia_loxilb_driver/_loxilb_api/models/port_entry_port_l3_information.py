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

T = TypeVar("T", bound="PortEntryPortL3Information")


@_attrs_define
class PortEntryPortL3Information:
    """
    Attributes:
        routed (Union[Unset, bool]): Is routed or not
        i_pv_4_address (Union[Unset, List[str]]): List of IP address v4
        i_pv_6_address (Union[Unset, List[str]]): List of the IP address v6
    """

    routed: Union[Unset, bool] = UNSET
    i_pv_4_address: Union[Unset, List[str]] = UNSET
    i_pv_6_address: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        routed = self.routed

        i_pv_4_address: Union[Unset, List[str]] = UNSET
        if not isinstance(self.i_pv_4_address, Unset):
            i_pv_4_address = self.i_pv_4_address

        i_pv_6_address: Union[Unset, List[str]] = UNSET
        if not isinstance(self.i_pv_6_address, Unset):
            i_pv_6_address = self.i_pv_6_address

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if routed is not UNSET:
            field_dict["routed"] = routed
        if i_pv_4_address is not UNSET:
            field_dict["IPv4Address"] = i_pv_4_address
        if i_pv_6_address is not UNSET:
            field_dict["IPv6Address"] = i_pv_6_address

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        routed = d.pop("routed", UNSET)

        i_pv_4_address = cast(List[str], d.pop("IPv4Address", UNSET))

        i_pv_6_address = cast(List[str], d.pop("IPv6Address", UNSET))

        port_entry_port_l3_information = cls(
            routed=routed,
            i_pv_4_address=i_pv_4_address,
            i_pv_6_address=i_pv_6_address,
        )

        port_entry_port_l3_information.additional_properties = d
        return port_entry_port_l3_information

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
