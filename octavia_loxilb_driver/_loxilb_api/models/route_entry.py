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

T = TypeVar("T", bound="RouteEntry")


@_attrs_define
class RouteEntry:
    """
    Attributes:
        destination_ip_net (str): IP address and netmask
        gateway (str): IP address for nexthop
        protocol (Union[Unset, str]): Protocol type of the route like "static"
    """

    destination_ip_net: str
    gateway: str
    protocol: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        destination_ip_net = self.destination_ip_net

        gateway = self.gateway

        protocol = self.protocol

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "destinationIPNet": destination_ip_net,
                "gateway": gateway,
            }
        )
        if protocol is not UNSET:
            field_dict["protocol"] = protocol

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        destination_ip_net = d.pop("destinationIPNet")

        gateway = d.pop("gateway")

        protocol = d.pop("protocol", UNSET)

        route_entry = cls(
            destination_ip_net=destination_ip_net,
            gateway=gateway,
            protocol=protocol,
        )

        route_entry.additional_properties = d
        return route_entry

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
