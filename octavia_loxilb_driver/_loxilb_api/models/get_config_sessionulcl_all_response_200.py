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
    from ..models.session_ul_cl_entry import SessionUlClEntry


T = TypeVar("T", bound="GetConfigSessionulclAllResponse200")


@_attrs_define
class GetConfigSessionulclAllResponse200:
    """
    Attributes:
        ulcl_attr (Union[Unset, List['SessionUlClEntry']]):
    """

    ulcl_attr: Union[Unset, List["SessionUlClEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.session_ul_cl_entry import SessionUlClEntry

        ulcl_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.ulcl_attr, Unset):
            ulcl_attr = []
            for ulcl_attr_item_data in self.ulcl_attr:
                ulcl_attr_item = ulcl_attr_item_data.to_dict()
                ulcl_attr.append(ulcl_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if ulcl_attr is not UNSET:
            field_dict["ulclAttr"] = ulcl_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.session_ul_cl_entry import SessionUlClEntry

        d = src_dict.copy()
        ulcl_attr = []
        _ulcl_attr = d.pop("ulclAttr", UNSET)
        for ulcl_attr_item_data in _ulcl_attr or []:
            ulcl_attr_item = SessionUlClEntry.from_dict(ulcl_attr_item_data)

            ulcl_attr.append(ulcl_attr_item)

        get_config_sessionulcl_all_response_200 = cls(
            ulcl_attr=ulcl_attr,
        )

        get_config_sessionulcl_all_response_200.additional_properties = d
        return get_config_sessionulcl_all_response_200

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
