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

T = TypeVar("T", bound="GetConfigCorsAllResponse200")


@_attrs_define
class GetConfigCorsAllResponse200:
    """
    Attributes:
        cors_attr (Union[Unset, List[str]]):
    """

    cors_attr: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        cors_attr: Union[Unset, List[str]] = UNSET
        if not isinstance(self.cors_attr, Unset):
            cors_attr = self.cors_attr

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if cors_attr is not UNSET:
            field_dict["corsAttr"] = cors_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        cors_attr = cast(List[str], d.pop("corsAttr", UNSET))

        get_config_cors_all_response_200 = cls(
            cors_attr=cors_attr,
        )

        get_config_cors_all_response_200.additional_properties = d
        return get_config_cors_all_response_200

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
