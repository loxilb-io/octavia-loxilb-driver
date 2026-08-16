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
    from ..models.session_entry import SessionEntry


T = TypeVar("T", bound="GetConfigSessionAllResponse200")


@_attrs_define
class GetConfigSessionAllResponse200:
    """
    Attributes:
        session_attr (Union[Unset, List['SessionEntry']]):
    """

    session_attr: Union[Unset, List["SessionEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.session_entry import SessionEntry

        session_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.session_attr, Unset):
            session_attr = []
            for session_attr_item_data in self.session_attr:
                session_attr_item = session_attr_item_data.to_dict()
                session_attr.append(session_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if session_attr is not UNSET:
            field_dict["sessionAttr"] = session_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.session_entry import SessionEntry

        d = src_dict.copy()
        session_attr = []
        _session_attr = d.pop("sessionAttr", UNSET)
        for session_attr_item_data in _session_attr or []:
            session_attr_item = SessionEntry.from_dict(session_attr_item_data)

            session_attr.append(session_attr_item)

        get_config_session_all_response_200 = cls(
            session_attr=session_attr,
        )

        get_config_session_all_response_200.additional_properties = d
        return get_config_session_all_response_200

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
