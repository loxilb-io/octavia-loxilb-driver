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
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length import (
        BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength,
    )
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_as_path_set import (
        BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet,
    )
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_community_set import (
        BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet,
    )
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_ext_community_set import (
        BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet,
    )
    from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set import (
        BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet,
    )


T = TypeVar("T", bound="BGPPolicyDefinitionsStatementConditionsBgpConditions")


@_attrs_define
class BGPPolicyDefinitionsStatementConditionsBgpConditions:
    """
    Attributes:
        afi_safi_in (Union[Unset, List[str]]):
        as_path_length (Union[Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength]):
        match_as_path_set (Union[Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet]):
        match_community_set (Union[Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet]):
        match_ext_community_set (Union[Unset,
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet]):
        match_large_community_set (Union[Unset,
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet]):
        next_hop_in_list (Union[Unset, List[str]]):
        rpki (Union[Unset, str]):
        route_type (Union[Unset, str]):
    """

    afi_safi_in: Union[Unset, List[str]] = UNSET
    as_path_length: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength"
    ] = UNSET
    match_as_path_set: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet"
    ] = UNSET
    match_community_set: Union[
        Unset, "BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet"
    ] = UNSET
    match_ext_community_set: Union[
        Unset,
        "BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet",
    ] = UNSET
    match_large_community_set: Union[
        Unset,
        "BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet",
    ] = UNSET
    next_hop_in_list: Union[Unset, List[str]] = UNSET
    rpki: Union[Unset, str] = UNSET
    route_type: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_as_path_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_ext_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet,
        )

        afi_safi_in: Union[Unset, List[str]] = UNSET
        if not isinstance(self.afi_safi_in, Unset):
            afi_safi_in = self.afi_safi_in

        as_path_length: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.as_path_length, Unset):
            as_path_length = self.as_path_length.to_dict()

        match_as_path_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_as_path_set, Unset):
            match_as_path_set = self.match_as_path_set.to_dict()

        match_community_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_community_set, Unset):
            match_community_set = self.match_community_set.to_dict()

        match_ext_community_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_ext_community_set, Unset):
            match_ext_community_set = self.match_ext_community_set.to_dict()

        match_large_community_set: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.match_large_community_set, Unset):
            match_large_community_set = self.match_large_community_set.to_dict()

        next_hop_in_list: Union[Unset, List[str]] = UNSET
        if not isinstance(self.next_hop_in_list, Unset):
            next_hop_in_list = self.next_hop_in_list

        rpki = self.rpki

        route_type = self.route_type

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if afi_safi_in is not UNSET:
            field_dict["afiSafiIn"] = afi_safi_in
        if as_path_length is not UNSET:
            field_dict["asPathLength"] = as_path_length
        if match_as_path_set is not UNSET:
            field_dict["matchAsPathSet"] = match_as_path_set
        if match_community_set is not UNSET:
            field_dict["matchCommunitySet"] = match_community_set
        if match_ext_community_set is not UNSET:
            field_dict["matchExtCommunitySet"] = match_ext_community_set
        if match_large_community_set is not UNSET:
            field_dict["matchLargeCommunitySet"] = match_large_community_set
        if next_hop_in_list is not UNSET:
            field_dict["nextHopInList"] = next_hop_in_list
        if rpki is not UNSET:
            field_dict["rpki"] = rpki
        if route_type is not UNSET:
            field_dict["routeType"] = route_type

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_as_path_length import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_as_path_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_ext_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet,
        )
        from ..models.bgp_policy_definitions_statement_conditions_bgp_conditions_match_large_community_set import (
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet,
        )

        d = src_dict.copy()
        afi_safi_in = cast(List[str], d.pop("afiSafiIn", UNSET))

        _as_path_length = d.pop("asPathLength", UNSET)
        as_path_length: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength
        ]
        if isinstance(_as_path_length, Unset):
            as_path_length = UNSET
        else:
            as_path_length = BGPPolicyDefinitionsStatementConditionsBgpConditionsAsPathLength.from_dict(
                _as_path_length
            )

        _match_as_path_set = d.pop("matchAsPathSet", UNSET)
        match_as_path_set: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet
        ]
        if isinstance(_match_as_path_set, Unset):
            match_as_path_set = UNSET
        else:
            match_as_path_set = BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchAsPathSet.from_dict(
                _match_as_path_set
            )

        _match_community_set = d.pop("matchCommunitySet", UNSET)
        match_community_set: Union[
            Unset, BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet
        ]
        if isinstance(_match_community_set, Unset):
            match_community_set = UNSET
        else:
            match_community_set = BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchCommunitySet.from_dict(
                _match_community_set
            )

        _match_ext_community_set = d.pop("matchExtCommunitySet", UNSET)
        match_ext_community_set: Union[
            Unset,
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet,
        ]
        if isinstance(_match_ext_community_set, Unset):
            match_ext_community_set = UNSET
        else:
            match_ext_community_set = BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchExtCommunitySet.from_dict(
                _match_ext_community_set
            )

        _match_large_community_set = d.pop("matchLargeCommunitySet", UNSET)
        match_large_community_set: Union[
            Unset,
            BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet,
        ]
        if isinstance(_match_large_community_set, Unset):
            match_large_community_set = UNSET
        else:
            match_large_community_set = BGPPolicyDefinitionsStatementConditionsBgpConditionsMatchLargeCommunitySet.from_dict(
                _match_large_community_set
            )

        next_hop_in_list = cast(List[str], d.pop("nextHopInList", UNSET))

        rpki = d.pop("rpki", UNSET)

        route_type = d.pop("routeType", UNSET)

        bgp_policy_definitions_statement_conditions_bgp_conditions = cls(
            afi_safi_in=afi_safi_in,
            as_path_length=as_path_length,
            match_as_path_set=match_as_path_set,
            match_community_set=match_community_set,
            match_ext_community_set=match_ext_community_set,
            match_large_community_set=match_large_community_set,
            next_hop_in_list=next_hop_in_list,
            rpki=rpki,
            route_type=route_type,
        )

        bgp_policy_definitions_statement_conditions_bgp_conditions.additional_properties = d
        return bgp_policy_definitions_statement_conditions_bgp_conditions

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
