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

T = TypeVar("T", bound="PortEntryPortSoftwareInformation")


@_attrs_define
class PortEntryPortSoftwareInformation:
    """
    Attributes:
        os_id (Union[Unset, int]): The ID of the Port in the software(OS)
        port_type (Union[Unset, int]): port type
        port_prop (Union[Unset, int]): Priority of the port
        port_active (Union[Unset, bool]): Activation status of the port
        bpf_loaded (Union[Unset, bool]): The status of the eBPF loaded
    """

    os_id: Union[Unset, int] = UNSET
    port_type: Union[Unset, int] = UNSET
    port_prop: Union[Unset, int] = UNSET
    port_active: Union[Unset, bool] = UNSET
    bpf_loaded: Union[Unset, bool] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        os_id = self.os_id

        port_type = self.port_type

        port_prop = self.port_prop

        port_active = self.port_active

        bpf_loaded = self.bpf_loaded

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if os_id is not UNSET:
            field_dict["osId"] = os_id
        if port_type is not UNSET:
            field_dict["portType"] = port_type
        if port_prop is not UNSET:
            field_dict["portProp"] = port_prop
        if port_active is not UNSET:
            field_dict["portActive"] = port_active
        if bpf_loaded is not UNSET:
            field_dict["bpfLoaded"] = bpf_loaded

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        os_id = d.pop("osId", UNSET)

        port_type = d.pop("portType", UNSET)

        port_prop = d.pop("portProp", UNSET)

        port_active = d.pop("portActive", UNSET)

        bpf_loaded = d.pop("bpfLoaded", UNSET)

        port_entry_port_software_information = cls(
            os_id=os_id,
            port_type=port_type,
            port_prop=port_prop,
            port_active=port_active,
            bpf_loaded=bpf_loaded,
        )

        port_entry_port_software_information.additional_properties = d
        return port_entry_port_software_information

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
