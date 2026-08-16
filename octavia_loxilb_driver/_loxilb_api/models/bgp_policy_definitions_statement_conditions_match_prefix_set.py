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

T = TypeVar("T", bound="BGPPolicyDefinitionsStatementConditionsMatchPrefixSet")


@_attrs_define
class BGPPolicyDefinitionsStatementConditionsMatchPrefixSet:
    """
    Attributes:
        match_set_option (Union[Unset, str]):
        prefix_set (Union[Unset, str]):
    """

    match_set_option: Union[Unset, str] = UNSET
    prefix_set: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        match_set_option = self.match_set_option

        prefix_set = self.prefix_set

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if match_set_option is not UNSET:
            field_dict["matchSetOption"] = match_set_option
        if prefix_set is not UNSET:
            field_dict["prefixSet"] = prefix_set

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        match_set_option = d.pop("matchSetOption", UNSET)

        prefix_set = d.pop("prefixSet", UNSET)

        bgp_policy_definitions_statement_conditions_match_prefix_set = cls(
            match_set_option=match_set_option,
            prefix_set=prefix_set,
        )

        bgp_policy_definitions_statement_conditions_match_prefix_set.additional_properties = d
        return bgp_policy_definitions_statement_conditions_match_prefix_set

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
