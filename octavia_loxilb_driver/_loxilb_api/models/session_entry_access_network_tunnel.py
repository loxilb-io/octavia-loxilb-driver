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

T = TypeVar("T", bound="SessionEntryAccessNetworkTunnel")


@_attrs_define
class SessionEntryAccessNetworkTunnel:
    """
    Attributes:
        te_id (Union[Unset, int]): ID of the tunnel
        tunnel_ip (Union[Unset, str]): Access network IP address
    """

    te_id: Union[Unset, int] = UNSET
    tunnel_ip: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        te_id = self.te_id

        tunnel_ip = self.tunnel_ip

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if te_id is not UNSET:
            field_dict["TeID"] = te_id
        if tunnel_ip is not UNSET:
            field_dict["tunnelIP"] = tunnel_ip

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        te_id = d.pop("TeID", UNSET)

        tunnel_ip = d.pop("tunnelIP", UNSET)

        session_entry_access_network_tunnel = cls(
            te_id=te_id,
            tunnel_ip=tunnel_ip,
        )

        session_entry_access_network_tunnel.additional_properties = d
        return session_entry_access_network_tunnel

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
