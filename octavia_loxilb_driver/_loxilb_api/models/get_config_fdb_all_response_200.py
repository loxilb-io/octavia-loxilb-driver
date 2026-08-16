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
    from ..models.fdb_entry import FDBEntry


T = TypeVar("T", bound="GetConfigFdbAllResponse200")


@_attrs_define
class GetConfigFdbAllResponse200:
    """
    Attributes:
        fdb_attr (Union[Unset, List['FDBEntry']]):
    """

    fdb_attr: Union[Unset, List["FDBEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.fdb_entry import FDBEntry

        fdb_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.fdb_attr, Unset):
            fdb_attr = []
            for fdb_attr_item_data in self.fdb_attr:
                fdb_attr_item = fdb_attr_item_data.to_dict()
                fdb_attr.append(fdb_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if fdb_attr is not UNSET:
            field_dict["fdbAttr"] = fdb_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.fdb_entry import FDBEntry

        d = src_dict.copy()
        fdb_attr = []
        _fdb_attr = d.pop("fdbAttr", UNSET)
        for fdb_attr_item_data in _fdb_attr or []:
            fdb_attr_item = FDBEntry.from_dict(fdb_attr_item_data)

            fdb_attr.append(fdb_attr_item)

        get_config_fdb_all_response_200 = cls(
            fdb_attr=fdb_attr,
        )

        get_config_fdb_all_response_200.additional_properties = d
        return get_config_fdb_all_response_200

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
