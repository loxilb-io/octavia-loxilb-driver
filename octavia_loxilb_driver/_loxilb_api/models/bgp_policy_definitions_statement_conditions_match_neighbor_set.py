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

T = TypeVar("T", bound="BGPPolicyDefinitionsStatementConditionsMatchNeighborSet")


@_attrs_define
class BGPPolicyDefinitionsStatementConditionsMatchNeighborSet:
    """
    Attributes:
        match_set_option (Union[Unset, str]):
        neighbor_set (Union[Unset, str]):
    """

    match_set_option: Union[Unset, str] = UNSET
    neighbor_set: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        match_set_option = self.match_set_option

        neighbor_set = self.neighbor_set

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if match_set_option is not UNSET:
            field_dict["matchSetOption"] = match_set_option
        if neighbor_set is not UNSET:
            field_dict["neighborSet"] = neighbor_set

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        match_set_option = d.pop("matchSetOption", UNSET)

        neighbor_set = d.pop("neighborSet", UNSET)

        bgp_policy_definitions_statement_conditions_match_neighbor_set = cls(
            match_set_option=match_set_option,
            neighbor_set=neighbor_set,
        )

        bgp_policy_definitions_statement_conditions_match_neighbor_set.additional_properties = d
        return bgp_policy_definitions_statement_conditions_match_neighbor_set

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
