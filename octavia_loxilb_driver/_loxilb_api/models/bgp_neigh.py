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

T = TypeVar("T", bound="BGPNeigh")


@_attrs_define
class BGPNeigh:
    """
    Attributes:
        ip_address (str): BGP Neighbor IP address
        remote_as (int): Remote AS number
        remote_port (Union[Unset, int]): Remote Connect Port (default 179)
        set_multi_hop (Union[Unset, bool]): Enable multi-hop peering (if needed)
    """

    ip_address: str
    remote_as: int
    remote_port: Union[Unset, int] = UNSET
    set_multi_hop: Union[Unset, bool] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ip_address = self.ip_address

        remote_as = self.remote_as

        remote_port = self.remote_port

        set_multi_hop = self.set_multi_hop

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ipAddress": ip_address,
                "remoteAs": remote_as,
            }
        )
        if remote_port is not UNSET:
            field_dict["remotePort"] = remote_port
        if set_multi_hop is not UNSET:
            field_dict["setMultiHop"] = set_multi_hop

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ip_address = d.pop("ipAddress")

        remote_as = d.pop("remoteAs")

        remote_port = d.pop("remotePort", UNSET)

        set_multi_hop = d.pop("setMultiHop", UNSET)

        bgp_neigh = cls(
            ip_address=ip_address,
            remote_as=remote_as,
            remote_port=remote_port,
            set_multi_hop=set_multi_hop,
        )

        bgp_neigh.additional_properties = d
        return bgp_neigh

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
