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

T = TypeVar("T", bound="BGPGlobalConfig")


@_attrs_define
class BGPGlobalConfig:
    """
    Attributes:
        router_id (str): BGP Router ID
        local_as (int): Local AS number
        set_next_hop_self (Union[Unset, bool]): Adds policy to set next hop as self, if enabled
        listen_port (Union[Unset, int]): Listen port (default 179)
    """

    router_id: str
    local_as: int
    set_next_hop_self: Union[Unset, bool] = UNSET
    listen_port: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        router_id = self.router_id

        local_as = self.local_as

        set_next_hop_self = self.set_next_hop_self

        listen_port = self.listen_port

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "routerId": router_id,
                "localAs": local_as,
            }
        )
        if set_next_hop_self is not UNSET:
            field_dict["SetNextHopSelf"] = set_next_hop_self
        if listen_port is not UNSET:
            field_dict["listenPort"] = listen_port

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        router_id = d.pop("routerId")

        local_as = d.pop("localAs")

        set_next_hop_self = d.pop("SetNextHopSelf", UNSET)

        listen_port = d.pop("listenPort", UNSET)

        bgp_global_config = cls(
            router_id=router_id,
            local_as=local_as,
            set_next_hop_self=set_next_hop_self,
            listen_port=listen_port,
        )

        bgp_global_config.additional_properties = d
        return bgp_global_config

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
