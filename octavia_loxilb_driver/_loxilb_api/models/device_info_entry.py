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

T = TypeVar("T", bound="DeviceInfoEntry")


@_attrs_define
class DeviceInfoEntry:
    """
    Attributes:
        host_name (Union[Unset, str]): Device host name
        machine_id (Union[Unset, str]): Device machine ID
        boot_id (Union[Unset, str]): Boot ID in the linux
        os (Union[Unset, str]): Operation System of the device
        kernel (Union[Unset, str]): Kernel version of the device
        architecture (Union[Unset, str]): CPU architecture of the device
        uptime (Union[Unset, str]): system uptime
    """

    host_name: Union[Unset, str] = UNSET
    machine_id: Union[Unset, str] = UNSET
    boot_id: Union[Unset, str] = UNSET
    os: Union[Unset, str] = UNSET
    kernel: Union[Unset, str] = UNSET
    architecture: Union[Unset, str] = UNSET
    uptime: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        host_name = self.host_name

        machine_id = self.machine_id

        boot_id = self.boot_id

        os = self.os

        kernel = self.kernel

        architecture = self.architecture

        uptime = self.uptime

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if host_name is not UNSET:
            field_dict["hostName"] = host_name
        if machine_id is not UNSET:
            field_dict["machineID"] = machine_id
        if boot_id is not UNSET:
            field_dict["bootID"] = boot_id
        if os is not UNSET:
            field_dict["OS"] = os
        if kernel is not UNSET:
            field_dict["kernel"] = kernel
        if architecture is not UNSET:
            field_dict["architecture"] = architecture
        if uptime is not UNSET:
            field_dict["uptime"] = uptime

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        host_name = d.pop("hostName", UNSET)

        machine_id = d.pop("machineID", UNSET)

        boot_id = d.pop("bootID", UNSET)

        os = d.pop("OS", UNSET)

        kernel = d.pop("kernel", UNSET)

        architecture = d.pop("architecture", UNSET)

        uptime = d.pop("uptime", UNSET)

        device_info_entry = cls(
            host_name=host_name,
            machine_id=machine_id,
            boot_id=boot_id,
            os=os,
            kernel=kernel,
            architecture=architecture,
            uptime=uptime,
        )

        device_info_entry.additional_properties = d
        return device_info_entry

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
