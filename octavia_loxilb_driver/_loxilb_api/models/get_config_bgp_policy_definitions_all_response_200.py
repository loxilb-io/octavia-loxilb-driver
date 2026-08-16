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
    from ..models.bgp_policy_definitions_mod import BGPPolicyDefinitionsMod


T = TypeVar("T", bound="GetConfigBgpPolicyDefinitionsAllResponse200")


@_attrs_define
class GetConfigBgpPolicyDefinitionsAllResponse200:
    """
    Attributes:
        bgp_policy_attr (Union[Unset, List['BGPPolicyDefinitionsMod']]):
    """

    bgp_policy_attr: Union[Unset, List["BGPPolicyDefinitionsMod"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_mod import BGPPolicyDefinitionsMod

        bgp_policy_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.bgp_policy_attr, Unset):
            bgp_policy_attr = []
            for bgp_policy_attr_item_data in self.bgp_policy_attr:
                bgp_policy_attr_item = bgp_policy_attr_item_data.to_dict()
                bgp_policy_attr.append(bgp_policy_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if bgp_policy_attr is not UNSET:
            field_dict["bgpPolicyAttr"] = bgp_policy_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_mod import BGPPolicyDefinitionsMod

        d = src_dict.copy()
        bgp_policy_attr = []
        _bgp_policy_attr = d.pop("bgpPolicyAttr", UNSET)
        for bgp_policy_attr_item_data in _bgp_policy_attr or []:
            bgp_policy_attr_item = BGPPolicyDefinitionsMod.from_dict(
                bgp_policy_attr_item_data
            )

            bgp_policy_attr.append(bgp_policy_attr_item)

        get_config_bgp_policy_definitions_all_response_200 = cls(
            bgp_policy_attr=bgp_policy_attr,
        )

        get_config_bgp_policy_definitions_all_response_200.additional_properties = d
        return get_config_bgp_policy_definitions_all_response_200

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
