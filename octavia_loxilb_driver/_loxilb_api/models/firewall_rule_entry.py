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

T = TypeVar("T", bound="FirewallRuleEntry")


@_attrs_define
class FirewallRuleEntry:
    """
    Attributes:
        source_ip (Union[Unset, str]): Source IP in CIDR notation
        destination_ip (Union[Unset, str]): Destination IP in CIDR notation
        min_source_port (Union[Unset, int]): Minimum source port range
        max_source_port (Union[Unset, int]): Maximum  source port range
        min_destination_port (Union[Unset, int]): Minimum destination port range
        max_destination_port (Union[Unset, int]): Maximum  destination port range
        protocol (Union[Unset, int]): the protocol
        port_name (Union[Unset, str]): the incoming port
        preference (Union[Unset, int]): User preference for ordering
    """

    source_ip: Union[Unset, str] = UNSET
    destination_ip: Union[Unset, str] = UNSET
    min_source_port: Union[Unset, int] = UNSET
    max_source_port: Union[Unset, int] = UNSET
    min_destination_port: Union[Unset, int] = UNSET
    max_destination_port: Union[Unset, int] = UNSET
    protocol: Union[Unset, int] = UNSET
    port_name: Union[Unset, str] = UNSET
    preference: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        source_ip = self.source_ip

        destination_ip = self.destination_ip

        min_source_port = self.min_source_port

        max_source_port = self.max_source_port

        min_destination_port = self.min_destination_port

        max_destination_port = self.max_destination_port

        protocol = self.protocol

        port_name = self.port_name

        preference = self.preference

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if source_ip is not UNSET:
            field_dict["sourceIP"] = source_ip
        if destination_ip is not UNSET:
            field_dict["destinationIP"] = destination_ip
        if min_source_port is not UNSET:
            field_dict["minSourcePort"] = min_source_port
        if max_source_port is not UNSET:
            field_dict["maxSourcePort"] = max_source_port
        if min_destination_port is not UNSET:
            field_dict["minDestinationPort"] = min_destination_port
        if max_destination_port is not UNSET:
            field_dict["maxDestinationPort"] = max_destination_port
        if protocol is not UNSET:
            field_dict["protocol"] = protocol
        if port_name is not UNSET:
            field_dict["portName"] = port_name
        if preference is not UNSET:
            field_dict["preference"] = preference

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        source_ip = d.pop("sourceIP", UNSET)

        destination_ip = d.pop("destinationIP", UNSET)

        min_source_port = d.pop("minSourcePort", UNSET)

        max_source_port = d.pop("maxSourcePort", UNSET)

        min_destination_port = d.pop("minDestinationPort", UNSET)

        max_destination_port = d.pop("maxDestinationPort", UNSET)

        protocol = d.pop("protocol", UNSET)

        port_name = d.pop("portName", UNSET)

        preference = d.pop("preference", UNSET)

        firewall_rule_entry = cls(
            source_ip=source_ip,
            destination_ip=destination_ip,
            min_source_port=min_source_port,
            max_source_port=max_source_port,
            min_destination_port=min_destination_port,
            max_destination_port=max_destination_port,
            protocol=protocol,
            port_name=port_name,
            preference=preference,
        )

        firewall_rule_entry.additional_properties = d
        return firewall_rule_entry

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
