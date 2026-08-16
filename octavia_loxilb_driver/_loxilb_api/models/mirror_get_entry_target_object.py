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

T = TypeVar("T", bound="MirrorGetEntryTargetObject")


@_attrs_define
class MirrorGetEntryTargetObject:
    """
    Attributes:
        attachment (Union[Unset, int]): Target Attachment
        mirr_obj_name (Union[Unset, str]): Target Names
    """

    attachment: Union[Unset, int] = UNSET
    mirr_obj_name: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        attachment = self.attachment

        mirr_obj_name = self.mirr_obj_name

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if attachment is not UNSET:
            field_dict["attachment"] = attachment
        if mirr_obj_name is not UNSET:
            field_dict["mirrObjName"] = mirr_obj_name

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        attachment = d.pop("attachment", UNSET)

        mirr_obj_name = d.pop("mirrObjName", UNSET)

        mirror_get_entry_target_object = cls(
            attachment=attachment,
            mirr_obj_name=mirr_obj_name,
        )

        mirror_get_entry_target_object.additional_properties = d
        return mirror_get_entry_target_object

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
