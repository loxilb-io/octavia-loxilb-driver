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
    from ..models.file_system_info_entry import FileSystemInfoEntry


T = TypeVar("T", bound="GetStatusFilesystemResponse200")


@_attrs_define
class GetStatusFilesystemResponse200:
    """
    Attributes:
        filesystem_attr (Union[Unset, List['FileSystemInfoEntry']]):
    """

    filesystem_attr: Union[Unset, List["FileSystemInfoEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.file_system_info_entry import FileSystemInfoEntry

        filesystem_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.filesystem_attr, Unset):
            filesystem_attr = []
            for filesystem_attr_item_data in self.filesystem_attr:
                filesystem_attr_item = filesystem_attr_item_data.to_dict()
                filesystem_attr.append(filesystem_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if filesystem_attr is not UNSET:
            field_dict["filesystemAttr"] = filesystem_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.file_system_info_entry import FileSystemInfoEntry

        d = src_dict.copy()
        filesystem_attr = []
        _filesystem_attr = d.pop("filesystemAttr", UNSET)
        for filesystem_attr_item_data in _filesystem_attr or []:
            filesystem_attr_item = FileSystemInfoEntry.from_dict(
                filesystem_attr_item_data
            )

            filesystem_attr.append(filesystem_attr_item)

        get_status_filesystem_response_200 = cls(
            filesystem_attr=filesystem_attr,
        )

        get_status_filesystem_response_200.additional_properties = d
        return get_status_filesystem_response_200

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
