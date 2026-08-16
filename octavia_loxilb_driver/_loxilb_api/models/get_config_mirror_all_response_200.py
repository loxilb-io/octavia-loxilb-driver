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
    from ..models.mirror_get_entry import MirrorGetEntry


T = TypeVar("T", bound="GetConfigMirrorAllResponse200")


@_attrs_define
class GetConfigMirrorAllResponse200:
    """
    Attributes:
        mirr_attr (Union[Unset, List['MirrorGetEntry']]):
    """

    mirr_attr: Union[Unset, List["MirrorGetEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.mirror_get_entry import MirrorGetEntry

        mirr_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.mirr_attr, Unset):
            mirr_attr = []
            for mirr_attr_item_data in self.mirr_attr:
                mirr_attr_item = mirr_attr_item_data.to_dict()
                mirr_attr.append(mirr_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if mirr_attr is not UNSET:
            field_dict["mirrAttr"] = mirr_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.mirror_get_entry import MirrorGetEntry

        d = src_dict.copy()
        mirr_attr = []
        _mirr_attr = d.pop("mirrAttr", UNSET)
        for mirr_attr_item_data in _mirr_attr or []:
            mirr_attr_item = MirrorGetEntry.from_dict(mirr_attr_item_data)

            mirr_attr.append(mirr_attr_item)

        get_config_mirror_all_response_200 = cls(
            mirr_attr=mirr_attr,
        )

        get_config_mirror_all_response_200.additional_properties = d
        return get_config_mirror_all_response_200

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
