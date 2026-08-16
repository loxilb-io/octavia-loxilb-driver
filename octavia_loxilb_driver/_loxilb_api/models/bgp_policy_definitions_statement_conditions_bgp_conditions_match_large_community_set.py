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
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

T = TypeVar(
    "T",
    bound="BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet",
)


@_attrs_define
class BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet:
    """
    Attributes:
        community_set (Union[Unset, str]):
        match_set_options (Union[Unset, str]):
    """

    community_set: Union[Unset, str] = UNSET
    match_set_options: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        community_set = self.community_set

        match_set_options = self.match_set_options

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if community_set is not UNSET:
            field_dict["communitySet"] = community_set
        if match_set_options is not UNSET:
            field_dict["matchSetOptions"] = match_set_options

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        community_set = d.pop("communitySet", UNSET)

        match_set_options = d.pop("matchSetOptions", UNSET)

        bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set = cls(
            community_set=community_set,
            match_set_options=match_set_options,
        )

        bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set.additional_properties = d
        return bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set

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
