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

T = TypeVar("T", bound="FlowCountMetrics")


@_attrs_define
class FlowCountMetrics:
    """
    Attributes:
        active_conntrack_count (Union[Unset, float]):
        active_flow_count_tcp (Union[Unset, float]):
        active_flow_count_udp (Union[Unset, float]):
        active_flow_count_sctp (Union[Unset, float]):
        inactive_flow_count (Union[Unset, float]):
    """

    active_conntrack_count: Union[Unset, float] = UNSET
    active_flow_count_tcp: Union[Unset, float] = UNSET
    active_flow_count_udp: Union[Unset, float] = UNSET
    active_flow_count_sctp: Union[Unset, float] = UNSET
    inactive_flow_count: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        active_conntrack_count = self.active_conntrack_count

        active_flow_count_tcp = self.active_flow_count_tcp

        active_flow_count_udp = self.active_flow_count_udp

        active_flow_count_sctp = self.active_flow_count_sctp

        inactive_flow_count = self.inactive_flow_count

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if active_conntrack_count is not UNSET:
            field_dict["active_conntrack_count"] = active_conntrack_count
        if active_flow_count_tcp is not UNSET:
            field_dict["active_flow_count_tcp"] = active_flow_count_tcp
        if active_flow_count_udp is not UNSET:
            field_dict["active_flow_count_udp"] = active_flow_count_udp
        if active_flow_count_sctp is not UNSET:
            field_dict["active_flow_count_sctp"] = active_flow_count_sctp
        if inactive_flow_count is not UNSET:
            field_dict["inactive_flow_count"] = inactive_flow_count

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        active_conntrack_count = d.pop("active_conntrack_count", UNSET)

        active_flow_count_tcp = d.pop("active_flow_count_tcp", UNSET)

        active_flow_count_udp = d.pop("active_flow_count_udp", UNSET)

        active_flow_count_sctp = d.pop("active_flow_count_sctp", UNSET)

        inactive_flow_count = d.pop("inactive_flow_count", UNSET)

        flow_count_metrics = cls(
            active_conntrack_count=active_conntrack_count,
            active_flow_count_tcp=active_flow_count_tcp,
            active_flow_count_udp=active_flow_count_udp,
            active_flow_count_sctp=active_flow_count_sctp,
            inactive_flow_count=inactive_flow_count,
        )

        flow_count_metrics.additional_properties = d
        return flow_count_metrics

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
