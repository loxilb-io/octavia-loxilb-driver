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

T = TypeVar("T", bound="BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend")


@_attrs_define
class BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend:
    """
    Attributes:
        as_ (Union[Unset, str]):
        repeat_n (Union[Unset, int]):
    """

    as_: Union[Unset, str] = UNSET
    repeat_n: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        as_ = self.as_

        repeat_n = self.repeat_n

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if as_ is not UNSET:
            field_dict["as"] = as_
        if repeat_n is not UNSET:
            field_dict["repeatN"] = repeat_n

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        as_ = d.pop("as", UNSET)

        repeat_n = d.pop("repeatN", UNSET)

        bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend = cls(
            as_=as_,
            repeat_n=repeat_n,
        )

        bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend.additional_properties = d
        return bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend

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
