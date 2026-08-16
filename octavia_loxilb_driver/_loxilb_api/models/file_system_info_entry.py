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

T = TypeVar("T", bound="FileSystemInfoEntry")


@_attrs_define
class FileSystemInfoEntry:
    """
    Attributes:
        file_system (Union[Unset, str]): File system name mounted on this device
        type (Union[Unset, str]): File type (ex. nfs, ext4..)
        size (Union[Unset, str]): Boot ID in the linux
        used (Union[Unset, str]): size of used the disk
        avail (Union[Unset, str]): size of remain the disk
        use_percent (Union[Unset, str]): usage per total size
        mounted_on (Union[Unset, str]): path of the mounted on
    """

    file_system: Union[Unset, str] = UNSET
    type: Union[Unset, str] = UNSET
    size: Union[Unset, str] = UNSET
    used: Union[Unset, str] = UNSET
    avail: Union[Unset, str] = UNSET
    use_percent: Union[Unset, str] = UNSET
    mounted_on: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        file_system = self.file_system

        type = self.type

        size = self.size

        used = self.used

        avail = self.avail

        use_percent = self.use_percent

        mounted_on = self.mounted_on

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if file_system is not UNSET:
            field_dict["fileSystem"] = file_system
        if type is not UNSET:
            field_dict["type"] = type
        if size is not UNSET:
            field_dict["size"] = size
        if used is not UNSET:
            field_dict["used"] = used
        if avail is not UNSET:
            field_dict["avail"] = avail
        if use_percent is not UNSET:
            field_dict["usePercent"] = use_percent
        if mounted_on is not UNSET:
            field_dict["mountedOn"] = mounted_on

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        file_system = d.pop("fileSystem", UNSET)

        type = d.pop("type", UNSET)

        size = d.pop("size", UNSET)

        used = d.pop("used", UNSET)

        avail = d.pop("avail", UNSET)

        use_percent = d.pop("usePercent", UNSET)

        mounted_on = d.pop("mountedOn", UNSET)

        file_system_info_entry = cls(
            file_system=file_system,
            type=type,
            size=size,
            used=used,
            avail=avail,
            use_percent=use_percent,
            mounted_on=mounted_on,
        )

        file_system_info_entry.additional_properties = d
        return file_system_info_entry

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
