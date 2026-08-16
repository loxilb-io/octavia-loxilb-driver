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

T = TypeVar("T", bound="BGPNeighGetEntry")


@_attrs_define
class BGPNeighGetEntry:
    """
    Attributes:
        ip_address (Union[Unset, str]): BGP Neighbor IP address
        remote_as (Union[Unset, int]): Remote AS number
        state (Union[Unset, str]): Current state
        updowntime (Union[Unset, str]): Current uptime
    """

    ip_address: Union[Unset, str] = UNSET
    remote_as: Union[Unset, int] = UNSET
    state: Union[Unset, str] = UNSET
    updowntime: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ip_address = self.ip_address

        remote_as = self.remote_as

        state = self.state

        updowntime = self.updowntime

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if ip_address is not UNSET:
            field_dict["ipAddress"] = ip_address
        if remote_as is not UNSET:
            field_dict["remoteAs"] = remote_as
        if state is not UNSET:
            field_dict["state"] = state
        if updowntime is not UNSET:
            field_dict["updowntime"] = updowntime

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ip_address = d.pop("ipAddress", UNSET)

        remote_as = d.pop("remoteAs", UNSET)

        state = d.pop("state", UNSET)

        updowntime = d.pop("updowntime", UNSET)

        bgp_neigh_get_entry = cls(
            ip_address=ip_address,
            remote_as=remote_as,
            state=state,
            updowntime=updowntime,
        )

        bgp_neigh_get_entry.additional_properties = d
        return bgp_neigh_get_entry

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
