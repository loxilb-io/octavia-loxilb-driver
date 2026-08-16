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
    from ..models.policy_entry import PolicyEntry


T = TypeVar("T", bound="GetConfigPolicyAllResponse200")


@_attrs_define
class GetConfigPolicyAllResponse200:
    """
    Attributes:
        pol_attr (Union[Unset, List['PolicyEntry']]):
    """

    pol_attr: Union[Unset, List["PolicyEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.policy_entry import PolicyEntry

        pol_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.pol_attr, Unset):
            pol_attr = []
            for pol_attr_item_data in self.pol_attr:
                pol_attr_item = pol_attr_item_data.to_dict()
                pol_attr.append(pol_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if pol_attr is not UNSET:
            field_dict["polAttr"] = pol_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.policy_entry import PolicyEntry

        d = src_dict.copy()
        pol_attr = []
        _pol_attr = d.pop("polAttr", UNSET)
        for pol_attr_item_data in _pol_attr or []:
            pol_attr_item = PolicyEntry.from_dict(pol_attr_item_data)

            pol_attr.append(pol_attr_item)

        get_config_policy_all_response_200 = cls(
            pol_attr=pol_attr,
        )

        get_config_policy_all_response_200.additional_properties = d
        return get_config_policy_all_response_200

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
