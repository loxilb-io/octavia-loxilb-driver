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

T = TypeVar("T", bound="PortEntryPortL2Information")


@_attrs_define
class PortEntryPortL2Information:
    """
    Attributes:
        is_pvid (Union[Unset, bool]): Is PVID config or not
        vid (Union[Unset, int]): virtual lan id(VLAN ID)
    """

    is_pvid: Union[Unset, bool] = UNSET
    vid: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        is_pvid = self.is_pvid

        vid = self.vid

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if is_pvid is not UNSET:
            field_dict["isPvid"] = is_pvid
        if vid is not UNSET:
            field_dict["vid"] = vid

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        is_pvid = d.pop("isPvid", UNSET)

        vid = d.pop("vid", UNSET)

        port_entry_port_l2_information = cls(
            is_pvid=is_pvid,
            vid=vid,
        )

        port_entry_port_l2_information.additional_properties = d
        return port_entry_port_l2_information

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
