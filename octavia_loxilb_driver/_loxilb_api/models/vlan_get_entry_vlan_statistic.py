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

T = TypeVar("T", bound="VlanGetEntryVlanStatistic")


@_attrs_define
class VlanGetEntryVlanStatistic:
    """
    Attributes:
        in_bytes (Union[Unset, int]):
        in_packets (Union[Unset, int]):
        out_bytes (Union[Unset, int]):
        out_packets (Union[Unset, int]):
    """

    in_bytes: Union[Unset, int] = UNSET
    in_packets: Union[Unset, int] = UNSET
    out_bytes: Union[Unset, int] = UNSET
    out_packets: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        in_bytes = self.in_bytes

        in_packets = self.in_packets

        out_bytes = self.out_bytes

        out_packets = self.out_packets

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if in_bytes is not UNSET:
            field_dict["inBytes"] = in_bytes
        if in_packets is not UNSET:
            field_dict["inPackets"] = in_packets
        if out_bytes is not UNSET:
            field_dict["outBytes"] = out_bytes
        if out_packets is not UNSET:
            field_dict["outPackets"] = out_packets

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        in_bytes = d.pop("inBytes", UNSET)

        in_packets = d.pop("inPackets", UNSET)

        out_bytes = d.pop("outBytes", UNSET)

        out_packets = d.pop("outPackets", UNSET)

        vlan_get_entry_vlan_statistic = cls(
            in_bytes=in_bytes,
            in_packets=in_packets,
            out_bytes=out_bytes,
            out_packets=out_packets,
        )

        vlan_get_entry_vlan_statistic.additional_properties = d
        return vlan_get_entry_vlan_statistic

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
