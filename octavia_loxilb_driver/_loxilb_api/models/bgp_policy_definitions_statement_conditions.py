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
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions import (
        BGPPolicyDefinitionsStatementConditionsBgpConditions,
    )
    from ..models.bgp_policy_definitions_statement_conditions_match_neighbor_set import (
        BGPPolicyDefinitionsStatementConditionsMatchNeighborSet,
    )
    from ..models.bgp_policy_definitions_statement_conditions_match_prefix_set import (
        BGPPolicyDefinitionsStatementConditionsMatchPrefixSet,
    )


T = TypeVar("T", bound="BGPPolicyDefinitionsStatementConditions")


@_attrs_define
class BGPPolicyDefinitionsStatementConditions:
    """
    Attributes:
        bgp_conditions (Union[Unset, BGPPolicyDefinitionsStatementConditionsBgpConditions]):
        match_neighbor_set (Union[Unset, BGPPolicyDefinitionsStatementConditionsMatchNeighborSet]):
        match_prefix_set (Union[Unset, BGPPolicyDefinitionsStatementConditionsMatchPrefixSet]):
    """

    bgp_conditions: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsBgpConditions"
    ] = UNSET
    match_neighbor_set: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsMatchNeighborSet"
    ] = UNSET
    match_prefix_set: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsMatchPrefixSet"
    ] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions import (
            BGPPolicyDefinitionsStatementConditionsBgpConditions,
        )
        from ..models.bgp_policy_definitions_statement_conditions_match_neighbor_set import (
            BGPPolicyDefinitionsStatementConditionsMatchNeighborSet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_match_prefix_set import (
            BGPPolicyDefinitionsStatementConditionsMatchPrefixSet,
        )

        bgp_conditions: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.bgp_conditions, Unset):
            bgp_conditions = self.bgp_conditions.to_dict()

        match_neighbor_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_neighbor_set, Unset):
            match_neighbor_set = self.match_neighbor_set.to_dict()

        match_prefix_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_prefix_set, Unset):
            match_prefix_set = self.match_prefix_set.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if bgp_conditions is not UNSET:
            field_dict["bgpConditions"] = bgp_conditions
        if match_neighbor_set is not UNSET:
            field_dict["matchNeighborSet"] = match_neighbor_set
        if match_prefix_set is not UNSET:
            field_dict["matchPrefixSet"] = match_prefix_set

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions import (
            BGPPolicyDefinitionsStatementConditionsBgpConditions,
        )
        from ..models.bgp_policy_definitions_statement_conditions_match_neighbor_set import (
            BGPPolicyDefinitionsStatementConditionsMatchNeighborSet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_match_prefix_set import (
            BGPPolicyDefinitionsStatementConditionsMatchPrefixSet,
        )

        d = src_dict.copy()
        _bgp_conditions = d.pop("bgpConditions", UNSET)
        bgp_conditions: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsBgpConditions
        ]
        if isinstance(_bgp_conditions, Unset):
            bgp_conditions = UNSET
        else:
            bgp_conditions = (
                BGPPolicyDefinitionsStatementConditionsBgpConditions.from_dict(
                    _bgp_conditions
                )
            )

        _match_neighbor_set = d.pop("matchNeighborSet", UNSET)
        match_neighbor_set: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsMatchNeighborSet
        ]
        if isinstance(_match_neighbor_set, Unset):
            match_neighbor_set = UNSET
        else:
            match_neighbor_set = (
                BGPPolicyDefinitionsStatementConditionsMatchNeighborSet.from_dict(
                    _match_neighbor_set
                )
            )

        _match_prefix_set = d.pop("matchPrefixSet", UNSET)
        match_prefix_set: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsMatchPrefixSet
        ]
        if isinstance(_match_prefix_set, Unset):
            match_prefix_set = UNSET
        else:
            match_prefix_set = (
                BGPPolicyDefinitionsStatementConditionsMatchPrefixSet.from_dict(
                    _match_prefix_set
                )
            )

        bgp_policy_definitions_statement_conditions = cls(
            bgp_conditions=bgp_conditions,
            match_neighbor_set=match_neighbor_set,
            match_prefix_set=match_prefix_set,
        )

        bgp_policy_definitions_statement_conditions.additional_properties = d
        return bgp_policy_definitions_statement_conditions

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
