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

from ..models.mirror_entry_mirror_info_type import MirrorEntryMirrorInfoType
from ..types import UNSET, Unset

T = TypeVar("T", bound="MirrorEntryMirrorInfo")


@_attrs_define
class MirrorEntryMirrorInfo:
    """
    Attributes:
        type (Union[Unset, MirrorEntryMirrorInfoType]): One of MirrTypeSpan, MirrTypeRspan or
            MirrTypeErspan(0-MirrTypeSpan, 1-MirrTypeRspan, 2-MirrTypeErspan)
        port (Union[Unset, str]): Port where mirrored traffic needs to be sent
        vlan (Union[Unset, int]): For RSPAN we may need to send tagged mirror traffic
        remote_ip (Union[Unset, str]): For ERSPAN we may need to send tunnelled mirror traffic
        source_ip (Union[Unset, str]): For ERSPAN we may need to send tunnelled mirror traffic
        tunnel_id (Union[Unset, int]): mirror tunnel-id. For ERSPAN we may need to send tunnelled mirror traffic
    """

    type: Union[Unset, MirrorEntryMirrorInfoType] = UNSET
    port: Union[Unset, str] = UNSET
    vlan: Union[Unset, int] = UNSET
    remote_ip: Union[Unset, str] = UNSET
    source_ip: Union[Unset, str] = UNSET
    tunnel_id: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        type: Union[Unset, int] = UNSET
        if not isinstance(self.type, Unset):
            type = self.type.value

        port = self.port

        vlan = self.vlan

        remote_ip = self.remote_ip

        source_ip = self.source_ip

        tunnel_id = self.tunnel_id

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if type is not UNSET:
            field_dict["type"] = type
        if port is not UNSET:
            field_dict["port"] = port
        if vlan is not UNSET:
            field_dict["vlan"] = vlan
        if remote_ip is not UNSET:
            field_dict["remoteIP"] = remote_ip
        if source_ip is not UNSET:
            field_dict["sourceIP"] = source_ip
        if tunnel_id is not UNSET:
            field_dict["tunnelID"] = tunnel_id

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        _type = d.pop("type", UNSET)
        type: Union[Unset, MirrorEntryMirrorInfoType]
        if isinstance(_type, Unset):
            type = UNSET
        else:
            type = MirrorEntryMirrorInfoType(_type)

        port = d.pop("port", UNSET)

        vlan = d.pop("vlan", UNSET)

        remote_ip = d.pop("remoteIP", UNSET)

        source_ip = d.pop("sourceIP", UNSET)

        tunnel_id = d.pop("tunnelID", UNSET)

        mirror_entry_mirror_info = cls(
            type=type,
            port=port,
            vlan=vlan,
            remote_ip=remote_ip,
            source_ip=source_ip,
            tunnel_id=tunnel_id,
        )

        mirror_entry_mirror_info.additional_properties = d
        return mirror_entry_mirror_info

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
