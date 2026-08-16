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

T = TypeVar("T", bound="PortEntryPortHardwareInformation")


@_attrs_define
class PortEntryPortHardwareInformation:
    """
    Attributes:
        raw_mac_address (Union[Unset, List[int]]): MAC address written by byte array
        mac_address (Union[Unset, str]): MAC address of the port
        mtu (Union[Unset, int]): MTU of the port
        link (Union[Unset, bool]): link status
        state (Union[Unset, bool]): state...
        master (Union[Unset, str]): Port's mater
        real (Union[Unset, str]): real port..
        tunnel_id (Union[Unset, int]): Tunnel Id such as VxLAN.
    """

    raw_mac_address: Union[Unset, List[int]] = UNSET
    mac_address: Union[Unset, str] = UNSET
    mtu: Union[Unset, int] = UNSET
    link: Union[Unset, bool] = UNSET
    state: Union[Unset, bool] = UNSET
    master: Union[Unset, str] = UNSET
    real: Union[Unset, str] = UNSET
    tunnel_id: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        raw_mac_address: Union[Unset, List[int]] = UNSET
        if not isinstance(self.raw_mac_address, Unset):
            raw_mac_address = self.raw_mac_address

        mac_address = self.mac_address

        mtu = self.mtu

        link = self.link

        state = self.state

        master = self.master

        real = self.real

        tunnel_id = self.tunnel_id

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if raw_mac_address is not UNSET:
            field_dict["rawMacAddress"] = raw_mac_address
        if mac_address is not UNSET:
            field_dict["macAddress"] = mac_address
        if mtu is not UNSET:
            field_dict["mtu"] = mtu
        if link is not UNSET:
            field_dict["link"] = link
        if state is not UNSET:
            field_dict["state"] = state
        if master is not UNSET:
            field_dict["master"] = master
        if real is not UNSET:
            field_dict["real"] = real
        if tunnel_id is not UNSET:
            field_dict["tunnelId"] = tunnel_id

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        raw_mac_address = cast(List[int], d.pop("rawMacAddress", UNSET))

        mac_address = d.pop("macAddress", UNSET)

        mtu = d.pop("mtu", UNSET)

        link = d.pop("link", UNSET)

        state = d.pop("state", UNSET)

        master = d.pop("master", UNSET)

        real = d.pop("real", UNSET)

        tunnel_id = d.pop("tunnelId", UNSET)

        port_entry_port_hardware_information = cls(
            raw_mac_address=raw_mac_address,
            mac_address=mac_address,
            mtu=mtu,
            link=link,
            state=state,
            master=master,
            real=real,
            tunnel_id=tunnel_id,
        )

        port_entry_port_hardware_information.additional_properties = d
        return port_entry_port_hardware_information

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
