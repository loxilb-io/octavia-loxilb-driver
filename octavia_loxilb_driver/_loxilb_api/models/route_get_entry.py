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
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.route_get_entry_statistic import RouteGetEntryStatistic


T = TypeVar("T", bound="RouteGetEntry")


@_attrs_define
class RouteGetEntry:
    """
    Attributes:
        destination_ip_net (Union[Unset, str]): IP address and netmask
        gateway (Union[Unset, str]): IP address for nexthop
        hardware_mark (Union[Unset, int]): index of the route
        protocol (Union[Unset, str]): Route protocol
        flags (Union[Unset, str]): Route flags
        sync (Union[Unset, int]):
        statistic (Union[Unset, RouteGetEntryStatistic]):
    """

    destination_ip_net: Union[Unset, str] = UNSET
    gateway: Union[Unset, str] = UNSET
    hardware_mark: Union[Unset, int] = UNSET
    protocol: Union[Unset, str] = UNSET
    flags: Union[Unset, str] = UNSET
    sync: Union[Unset, int] = UNSET
    statistic: Union[Unset, "RouteGetEntryStatistic"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.route_get_entry_statistic import RouteGetEntryStatistic

        destination_ip_net = self.destination_ip_net

        gateway = self.gateway

        hardware_mark = self.hardware_mark

        protocol = self.protocol

        flags = self.flags

        sync = self.sync

        statistic: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.statistic, Unset):
            statistic = self.statistic.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if destination_ip_net is not UNSET:
            field_dict["destinationIPNet"] = destination_ip_net
        if gateway is not UNSET:
            field_dict["gateway"] = gateway
        if hardware_mark is not UNSET:
            field_dict["hardwareMark"] = hardware_mark
        if protocol is not UNSET:
            field_dict["protocol"] = protocol
        if flags is not UNSET:
            field_dict["flags"] = flags
        if sync is not UNSET:
            field_dict["sync"] = sync
        if statistic is not UNSET:
            field_dict["statistic"] = statistic

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.route_get_entry_statistic import RouteGetEntryStatistic

        d = src_dict.copy()
        destination_ip_net = d.pop("destinationIPNet", UNSET)

        gateway = d.pop("gateway", UNSET)

        hardware_mark = d.pop("hardwareMark", UNSET)

        protocol = d.pop("protocol", UNSET)

        flags = d.pop("flags", UNSET)

        sync = d.pop("sync", UNSET)

        _statistic = d.pop("statistic", UNSET)
        statistic: Union[Unset, RouteGetEntryStatistic]
        if isinstance(_statistic, Unset):
            statistic = UNSET
        else:
            statistic = RouteGetEntryStatistic.from_dict(_statistic)

        route_get_entry = cls(
            destination_ip_net=destination_ip_net,
            gateway=gateway,
            hardware_mark=hardware_mark,
            protocol=protocol,
            flags=flags,
            sync=sync,
            statistic=statistic,
        )

        route_get_entry.additional_properties = d
        return route_get_entry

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
