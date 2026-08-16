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
    from ..models.mirror_get_entry_mirror_info import MirrorGetEntryMirrorInfo
    from ..models.mirror_get_entry_target_object import MirrorGetEntryTargetObject


T = TypeVar("T", bound="MirrorGetEntry")


@_attrs_define
class MirrorGetEntry:
    """
    Attributes:
        sync (int): Sync - sync state
        mirror_ident (Union[Unset, str]): Mirror name
        mirror_info (Union[Unset, MirrorGetEntryMirrorInfo]):
        target_object (Union[Unset, MirrorGetEntryTargetObject]):
    """

    sync: int
    mirror_ident: Union[Unset, str] = UNSET
    mirror_info: Union[Unset, "MirrorGetEntryMirrorInfo"] = UNSET
    target_object: Union[Unset, "MirrorGetEntryTargetObject"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.mirror_get_entry_mirror_info import MirrorGetEntryMirrorInfo
        from ..models.mirror_get_entry_target_object import MirrorGetEntryTargetObject

        sync = self.sync

        mirror_ident = self.mirror_ident

        mirror_info: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.mirror_info, Unset):
            mirror_info = self.mirror_info.to_dict()

        target_object: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.target_object, Unset):
            target_object = self.target_object.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "sync": sync,
            }
        )
        if mirror_ident is not UNSET:
            field_dict["mirrorIdent"] = mirror_ident
        if mirror_info is not UNSET:
            field_dict["mirrorInfo"] = mirror_info
        if target_object is not UNSET:
            field_dict["targetObject"] = target_object

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.mirror_get_entry_mirror_info import MirrorGetEntryMirrorInfo
        from ..models.mirror_get_entry_target_object import MirrorGetEntryTargetObject

        d = src_dict.copy()
        sync = d.pop("sync")

        mirror_ident = d.pop("mirrorIdent", UNSET)

        _mirror_info = d.pop("mirrorInfo", UNSET)
        mirror_info: Union[Unset, MirrorGetEntryMirrorInfo]
        if isinstance(_mirror_info, Unset):
            mirror_info = UNSET
        else:
            mirror_info = MirrorGetEntryMirrorInfo.from_dict(_mirror_info)

        _target_object = d.pop("targetObject", UNSET)
        target_object: Union[Unset, MirrorGetEntryTargetObject]
        if isinstance(_target_object, Unset):
            target_object = UNSET
        else:
            target_object = MirrorGetEntryTargetObject.from_dict(_target_object)

        mirror_get_entry = cls(
            sync=sync,
            mirror_ident=mirror_ident,
            mirror_info=mirror_info,
            target_object=target_object,
        )

        mirror_get_entry.additional_properties = d
        return mirror_get_entry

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
