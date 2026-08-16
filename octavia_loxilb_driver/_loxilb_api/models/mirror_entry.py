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
    from ..models.mirror_entry_mirror_info import MirrorEntryMirrorInfo
    from ..models.mirror_entry_target_object import MirrorEntryTargetObject


T = TypeVar("T", bound="MirrorEntry")


@_attrs_define
class MirrorEntry:
    """
    Attributes:
        mirror_ident (str): Mirror name
        target_object (MirrorEntryTargetObject):
        mirror_info (Union[Unset, MirrorEntryMirrorInfo]):
    """

    mirror_ident: str
    target_object: "MirrorEntryTargetObject"
    mirror_info: Union[Unset, "MirrorEntryMirrorInfo"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.mirror_entry_mirror_info import MirrorEntryMirrorInfo
        from ..models.mirror_entry_target_object import MirrorEntryTargetObject

        mirror_ident = self.mirror_ident

        target_object = self.target_object.to_dict()

        mirror_info: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.mirror_info, Unset):
            mirror_info = self.mirror_info.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "mirrorIdent": mirror_ident,
                "targetObject": target_object,
            }
        )
        if mirror_info is not UNSET:
            field_dict["mirrorInfo"] = mirror_info

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.mirror_entry_mirror_info import MirrorEntryMirrorInfo
        from ..models.mirror_entry_target_object import MirrorEntryTargetObject

        d = src_dict.copy()
        mirror_ident = d.pop("mirrorIdent")

        target_object = MirrorEntryTargetObject.from_dict(d.pop("targetObject"))

        _mirror_info = d.pop("mirrorInfo", UNSET)
        mirror_info: Union[Unset, MirrorEntryMirrorInfo]
        if isinstance(_mirror_info, Unset):
            mirror_info = UNSET
        else:
            mirror_info = MirrorEntryMirrorInfo.from_dict(_mirror_info)

        mirror_entry = cls(
            mirror_ident=mirror_ident,
            target_object=target_object,
            mirror_info=mirror_info,
        )

        mirror_entry.additional_properties = d
        return mirror_entry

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
