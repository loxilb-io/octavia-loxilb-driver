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
    from ..models.bgp_policy_definitions_statement_actions import (
        BGPPolicyDefinitionsStatementActions,
    )
    from ..models.bgp_policy_definitions_statement_conditions import (
        BGPPolicyDefinitionsStatementConditions,
    )


T = TypeVar("T", bound="BGPPolicyDefinitionsStatement")


@_attrs_define
class BGPPolicyDefinitionsStatement:
    """
    Attributes:
        name (Union[Unset, str]):
        conditions (Union[Unset, BGPPolicyDefinitionsStatementConditions]):
        actions (Union[Unset, BGPPolicyDefinitionsStatementActions]):
    """

    name: Union[Unset, str] = UNSET
    conditions: Union[Unset, "BGPPolicyDefinitionsStatementConditions"] = UNSET
    actions: Union[Unset, "BGPPolicyDefinitionsStatementActions"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_statement_actions import (
            BGPPolicyDefinitionsStatementActions,
        )
        from ..models.bgp_policy_definitions_statement_conditions import (
            BGPPolicyDefinitionsStatementConditions,
        )

        name = self.name

        conditions: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.conditions, Unset):
            conditions = self.conditions.to_dict()

        actions: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.actions, Unset):
            actions = self.actions.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if name is not UNSET:
            field_dict["name"] = name
        if conditions is not UNSET:
            field_dict["conditions"] = conditions
        if actions is not UNSET:
            field_dict["actions"] = actions

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_statement_actions import (
            BGPPolicyDefinitionsStatementActions,
        )
        from ..models.bgp_policy_definitions_statement_conditions import (
            BGPPolicyDefinitionsStatementConditions,
        )

        d = src_dict.copy()
        name = d.pop("name", UNSET)

        _conditions = d.pop("conditions", UNSET)
        conditions: Union[Unset, BGPPolicyDefinitionsStatementConditions]
        if isinstance(_conditions, Unset):
            conditions = UNSET
        else:
            conditions = BGPPolicyDefinitionsStatementConditions.from_dict(_conditions)

        _actions = d.pop("actions", UNSET)
        actions: Union[Unset, BGPPolicyDefinitionsStatementActions]
        if isinstance(_actions, Unset):
            actions = UNSET
        else:
            actions = BGPPolicyDefinitionsStatementActions.from_dict(_actions)

        bgp_policy_definitions_statement = cls(
            name=name,
            conditions=conditions,
            actions=actions,
        )

        bgp_policy_definitions_statement.additional_properties = d
        return bgp_policy_definitions_statement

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
