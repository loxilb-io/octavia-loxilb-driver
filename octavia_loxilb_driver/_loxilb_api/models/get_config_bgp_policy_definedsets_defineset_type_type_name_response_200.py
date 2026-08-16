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
    from ..models.bgp_policy_defined_set_get_entry import BGPPolicyDefinedSetGetEntry


T = TypeVar("T", bound="GetConfigBgpPolicyDefinedsetsDefinesetTypeTypeNameResponse200")


@_attrs_define
class GetConfigBgpPolicyDefinedsetsDefinesetTypeTypeNameResponse200:
    """
    Attributes:
        definedsets_attr (Union[Unset, List['BGPPolicyDefinedSetGetEntry']]):
    """

    definedsets_attr: Union[Unset, List["BGPPolicyDefinedSetGetEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_defined_set_get_entry import (
            BGPPolicyDefinedSetGetEntry,
        )

        definedsets_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.definedsets_attr, Unset):
            definedsets_attr = []
            for definedsets_attr_item_data in self.definedsets_attr:
                definedsets_attr_item = definedsets_attr_item_data.to_dict()
                definedsets_attr.append(definedsets_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if definedsets_attr is not UNSET:
            field_dict["definedsetsAttr"] = definedsets_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_defined_set_get_entry import (
            BGPPolicyDefinedSetGetEntry,
        )

        d = src_dict.copy()
        definedsets_attr = []
        _definedsets_attr = d.pop("definedsetsAttr", UNSET)
        for definedsets_attr_item_data in _definedsets_attr or []:
            definedsets_attr_item = BGPPolicyDefinedSetGetEntry.from_dict(
                definedsets_attr_item_data
            )

            definedsets_attr.append(definedsets_attr_item)

        get_config_bgp_policy_definedsets_defineset_type_type_name_response_200 = cls(
            definedsets_attr=definedsets_attr,
        )

        get_config_bgp_policy_definedsets_defineset_type_type_name_response_200.additional_properties = d
        return get_config_bgp_policy_definedsets_defineset_type_type_name_response_200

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
