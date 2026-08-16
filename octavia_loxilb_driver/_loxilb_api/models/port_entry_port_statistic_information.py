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

T = TypeVar("T", bound="PortEntryPortStatisticInformation")


@_attrs_define
class PortEntryPortStatisticInformation:
    """
    Attributes:
        rx_bytes (Union[Unset, int]): Statistic of the ingress port bytes.
        tx_bytes (Union[Unset, int]): Statistic of the egress port bytes.
        rx_packets (Union[Unset, int]): Statistic of the number of ingress packets.
        tx_packets (Union[Unset, int]): Statistic of the number of egress packets.
        rx_errors (Union[Unset, int]): Statistic of the number of ingress Error packets.
        tx_errors (Union[Unset, int]): Statistic of the number of egress Error packets.
    """

    rx_bytes: Union[Unset, int] = UNSET
    tx_bytes: Union[Unset, int] = UNSET
    rx_packets: Union[Unset, int] = UNSET
    tx_packets: Union[Unset, int] = UNSET
    rx_errors: Union[Unset, int] = UNSET
    tx_errors: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        rx_bytes = self.rx_bytes

        tx_bytes = self.tx_bytes

        rx_packets = self.rx_packets

        tx_packets = self.tx_packets

        rx_errors = self.rx_errors

        tx_errors = self.tx_errors

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if rx_bytes is not UNSET:
            field_dict["rxBytes"] = rx_bytes
        if tx_bytes is not UNSET:
            field_dict["txBytes"] = tx_bytes
        if rx_packets is not UNSET:
            field_dict["rxPackets"] = rx_packets
        if tx_packets is not UNSET:
            field_dict["txPackets"] = tx_packets
        if rx_errors is not UNSET:
            field_dict["rxErrors"] = rx_errors
        if tx_errors is not UNSET:
            field_dict["txErrors"] = tx_errors

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        rx_bytes = d.pop("rxBytes", UNSET)

        tx_bytes = d.pop("txBytes", UNSET)

        rx_packets = d.pop("rxPackets", UNSET)

        tx_packets = d.pop("txPackets", UNSET)

        rx_errors = d.pop("rxErrors", UNSET)

        tx_errors = d.pop("txErrors", UNSET)

        port_entry_port_statistic_information = cls(
            rx_bytes=rx_bytes,
            tx_bytes=tx_bytes,
            rx_packets=rx_packets,
            tx_packets=tx_packets,
            rx_errors=rx_errors,
            tx_errors=tx_errors,
        )

        port_entry_port_statistic_information.additional_properties = d
        return port_entry_port_statistic_information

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
