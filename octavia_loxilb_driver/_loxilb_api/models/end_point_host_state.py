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

T = TypeVar("T", bound="EndPointHostState")


@_attrs_define
class EndPointHostState:
    """
    Attributes:
        host_name (Union[Unset, str]): Host name in CIDR
        ep_port (Union[Unset, int]): The end-point port (0 if not applicable)
        ep_proto (Union[Unset, str]): The end-point prototype (tcp,udp,sctp,icmp,http(s), empty if not applicable)
        state (Union[Unset, str]): Host state string ("green", "yellow", "red" )
    """

    host_name: Union[Unset, str] = UNSET
    ep_port: Union[Unset, int] = UNSET
    ep_proto: Union[Unset, str] = UNSET
    state: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        host_name = self.host_name

        ep_port = self.ep_port

        ep_proto = self.ep_proto

        state = self.state

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if host_name is not UNSET:
            field_dict["hostName"] = host_name
        if ep_port is not UNSET:
            field_dict["epPort"] = ep_port
        if ep_proto is not UNSET:
            field_dict["epProto"] = ep_proto
        if state is not UNSET:
            field_dict["state"] = state

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        host_name = d.pop("hostName", UNSET)

        ep_port = d.pop("epPort", UNSET)

        ep_proto = d.pop("epProto", UNSET)

        state = d.pop("state", UNSET)

        end_point_host_state = cls(
            host_name=host_name,
            ep_port=ep_port,
            ep_proto=ep_proto,
            state=state,
        )

        end_point_host_state.additional_properties = d
        return end_point_host_state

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
