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
    from ..models.process_info_entry import ProcessInfoEntry


T = TypeVar("T", bound="GetStatusProcessResponse200")


@_attrs_define
class GetStatusProcessResponse200:
    """
    Attributes:
        process_attr (Union[Unset, List['ProcessInfoEntry']]):
    """

    process_attr: Union[Unset, List["ProcessInfoEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.process_info_entry import ProcessInfoEntry

        process_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.process_attr, Unset):
            process_attr = []
            for process_attr_item_data in self.process_attr:
                process_attr_item = process_attr_item_data.to_dict()
                process_attr.append(process_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if process_attr is not UNSET:
            field_dict["processAttr"] = process_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.process_info_entry import ProcessInfoEntry

        d = src_dict.copy()
        process_attr = []
        _process_attr = d.pop("processAttr", UNSET)
        for process_attr_item_data in _process_attr or []:
            process_attr_item = ProcessInfoEntry.from_dict(process_attr_item_data)

            process_attr.append(process_attr_item)

        get_status_process_response_200 = cls(
            process_attr=process_attr,
        )

        get_status_process_response_200.additional_properties = d
        return get_status_process_response_200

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
