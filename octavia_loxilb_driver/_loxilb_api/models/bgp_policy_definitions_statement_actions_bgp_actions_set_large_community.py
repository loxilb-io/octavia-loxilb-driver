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

T = TypeVar(
    "T", bound="BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity"
)


@_attrs_define
class BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity:
    """
    Attributes:
        options (Union[Unset, str]):
        set_community_method (Union[Unset, List[str]]):
    """

    options: Union[Unset, str] = UNSET
    set_community_method: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        options = self.options

        set_community_method: Union[Unset, List[str]] = UNSET
        if not isinstance(self.set_community_method, Unset):
            set_community_method = self.set_community_method

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if options is not UNSET:
            field_dict["options"] = options
        if set_community_method is not UNSET:
            field_dict["setCommunityMethod"] = set_community_method

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        options = d.pop("options", UNSET)

        set_community_method = cast(List[str], d.pop("setCommunityMethod", UNSET))

        bgp_policy_definitions_statement_actions_bgp_actions_set_large_community = cls(
            options=options,
            set_community_method=set_community_method,
        )

        bgp_policy_definitions_statement_actions_bgp_actions_set_large_community.additional_properties = d
        return bgp_policy_definitions_statement_actions_bgp_actions_set_large_community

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
