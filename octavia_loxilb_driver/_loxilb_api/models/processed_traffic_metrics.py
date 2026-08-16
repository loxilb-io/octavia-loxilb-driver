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

T = TypeVar("T", bound="ProcessedTrafficMetrics")


@_attrs_define
class ProcessedTrafficMetrics:
    """
    Attributes:
        processed_bytes (Union[Unset, float]):
        processed_tcp_bytes (Union[Unset, float]):
        processed_sctp_bytes (Union[Unset, float]):
        processed_udp_bytes (Union[Unset, float]):
        processed_packets (Union[Unset, float]):
    """

    processed_bytes: Union[Unset, float] = UNSET
    processed_tcp_bytes: Union[Unset, float] = UNSET
    processed_sctp_bytes: Union[Unset, float] = UNSET
    processed_udp_bytes: Union[Unset, float] = UNSET
    processed_packets: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        processed_bytes = self.processed_bytes

        processed_tcp_bytes = self.processed_tcp_bytes

        processed_sctp_bytes = self.processed_sctp_bytes

        processed_udp_bytes = self.processed_udp_bytes

        processed_packets = self.processed_packets

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if processed_bytes is not UNSET:
            field_dict["processed_bytes"] = processed_bytes
        if processed_tcp_bytes is not UNSET:
            field_dict["processed_tcp_bytes"] = processed_tcp_bytes
        if processed_sctp_bytes is not UNSET:
            field_dict["processed_sctp_bytes"] = processed_sctp_bytes
        if processed_udp_bytes is not UNSET:
            field_dict["processed_udp_bytes"] = processed_udp_bytes
        if processed_packets is not UNSET:
            field_dict["processed_packets"] = processed_packets

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        processed_bytes = d.pop("processed_bytes", UNSET)

        processed_tcp_bytes = d.pop("processed_tcp_bytes", UNSET)

        processed_sctp_bytes = d.pop("processed_sctp_bytes", UNSET)

        processed_udp_bytes = d.pop("processed_udp_bytes", UNSET)

        processed_packets = d.pop("processed_packets", UNSET)

        processed_traffic_metrics = cls(
            processed_bytes=processed_bytes,
            processed_tcp_bytes=processed_tcp_bytes,
            processed_sctp_bytes=processed_sctp_bytes,
            processed_udp_bytes=processed_udp_bytes,
            processed_packets=processed_packets,
        )

        processed_traffic_metrics.additional_properties = d
        return processed_traffic_metrics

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
