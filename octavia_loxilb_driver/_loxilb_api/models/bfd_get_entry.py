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

T = TypeVar("T", bound="BfdGetEntry")


@_attrs_define
class BfdGetEntry:
    """
    Attributes:
        instance (Union[Unset, str]): Instance name
        remote_ip (Union[Unset, str]): Remote IP
        source_ip (Union[Unset, str]): Source IP to be used for BFD session
        port (Union[Unset, int]): port number to be used for BFD session
        interval (Union[Unset, int]): Tx interval between BFD packets(in microseconds)
        retry_count (Union[Unset, int]): Retry Count to detect failure
        state (Union[Unset, str]): Current state for BFD session
    """

    instance: Union[Unset, str] = UNSET
    remote_ip: Union[Unset, str] = UNSET
    source_ip: Union[Unset, str] = UNSET
    port: Union[Unset, int] = UNSET
    interval: Union[Unset, int] = UNSET
    retry_count: Union[Unset, int] = UNSET
    state: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        instance = self.instance

        remote_ip = self.remote_ip

        source_ip = self.source_ip

        port = self.port

        interval = self.interval

        retry_count = self.retry_count

        state = self.state

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if instance is not UNSET:
            field_dict["instance"] = instance
        if remote_ip is not UNSET:
            field_dict["remoteIp"] = remote_ip
        if source_ip is not UNSET:
            field_dict["sourceIP"] = source_ip
        if port is not UNSET:
            field_dict["port"] = port
        if interval is not UNSET:
            field_dict["interval"] = interval
        if retry_count is not UNSET:
            field_dict["retryCount"] = retry_count
        if state is not UNSET:
            field_dict["state"] = state

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        instance = d.pop("instance", UNSET)

        remote_ip = d.pop("remoteIp", UNSET)

        source_ip = d.pop("sourceIP", UNSET)

        port = d.pop("port", UNSET)

        interval = d.pop("interval", UNSET)

        retry_count = d.pop("retryCount", UNSET)

        state = d.pop("state", UNSET)

        bfd_get_entry = cls(
            instance=instance,
            remote_ip=remote_ip,
            source_ip=source_ip,
            port=port,
            interval=interval,
            retry_count=retry_count,
            state=state,
        )

        bfd_get_entry.additional_properties = d
        return bfd_get_entry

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
