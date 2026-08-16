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
    "T", bound="BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength"
)


@_attrs_define
class BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength:
    """
    Attributes:
        operator (Union[Unset, str]):
        value (Union[Unset, int]):
    """

    operator: Union[Unset, str] = UNSET
    value: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        operator = self.operator

        value = self.value

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if operator is not UNSET:
            field_dict["operator"] = operator
        if value is not UNSET:
            field_dict["value"] = value

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        operator = d.pop("operator", UNSET)

        value = d.pop("value", UNSET)

        bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length = cls(
            operator=operator,
            value=value,
        )

        bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length.additional_properties = d
        return bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length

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
