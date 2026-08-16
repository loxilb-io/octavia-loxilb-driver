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
    from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend import (
        BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend,
    )
    from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_community import (
        BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity,
    )
    from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_ext_community import (
        BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity,
    )
    from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_large_community import (
        BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity,
    )


T = TypeVar("T", bound="BGPPolicyDefinitionsStatementActionsBgpActions")


@_attrs_define
class BGPPolicyDefinitionsStatementActionsBgpActions:
    """
    Attributes:
        set_med (Union[Unset, str]):
        set_next_hop (Union[Unset, str]):
        set_local_perf (Union[Unset, int]):
        set_community (Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity]):
        set_ext_community (Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity]):
        set_large_community (Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity]):
        set_as_path_prepend (Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend]):
    """

    set_med: Union[Unset, str] = UNSET
    set_next_hop: Union[Unset, str] = UNSET
    set_local_perf: Union[Unset, int] = UNSET
    set_community: Union[
        Unset, "BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity"
    ] = UNSET
    set_ext_community: Union[
        Unset, "BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity"
    ] = UNSET
    set_large_community: Union[
        Unset, "BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity"
    ] = UNSET
    set_as_path_prepend: Union[
        Unset, "BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend"
    ] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_ext_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_large_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity,
        )

        set_med = self.set_med

        set_next_hop = self.set_next_hop

        set_local_perf = self.set_local_perf

        set_community: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.set_community, Unset):
            set_community = self.set_community.to_dict()

        set_ext_community: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.set_ext_community, Unset):
            set_ext_community = self.set_ext_community.to_dict()

        set_large_community: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.set_large_community, Unset):
            set_large_community = self.set_large_community.to_dict()

        set_as_path_prepend: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.set_as_path_prepend, Unset):
            set_as_path_prepend = self.set_as_path_prepend.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if set_med is not UNSET:
            field_dict["setMed"] = set_med
        if set_next_hop is not UNSET:
            field_dict["setNextHop"] = set_next_hop
        if set_local_perf is not UNSET:
            field_dict["setLocalPerf"] = set_local_perf
        if set_community is not UNSET:
            field_dict["setCommunity"] = set_community
        if set_ext_community is not UNSET:
            field_dict["setExtCommunity"] = set_ext_community
        if set_large_community is not UNSET:
            field_dict["setLargeCommunity"] = set_large_community
        if set_as_path_prepend is not UNSET:
            field_dict["setAsPathPrepend"] = set_as_path_prepend

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_as_path_prepend import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_ext_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity,
        )
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions_set_large_community import (
            BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity,
        )

        d = src_dict.copy()
        set_med = d.pop("setMed", UNSET)

        set_next_hop = d.pop("setNextHop", UNSET)

        set_local_perf = d.pop("setLocalPerf", UNSET)

        _set_community = d.pop("setCommunity", UNSET)
        set_community: Union[
            Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity
        ]
        if isinstance(_set_community, Unset):
            set_community = UNSET
        else:
            set_community = (
                BGPPolicyDefinitionsStatementActionsBgpActionsSetCommunity.from_dict(
                    _set_community
                )
            )

        _set_ext_community = d.pop("setExtCommunity", UNSET)
        set_ext_community: Union[
            Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity
        ]
        if isinstance(_set_ext_community, Unset):
            set_ext_community = UNSET
        else:
            set_ext_community = (
                BGPPolicyDefinitionsStatementActionsBgpActionsSetExtCommunity.from_dict(
                    _set_ext_community
                )
            )

        _set_large_community = d.pop("setLargeCommunity", UNSET)
        set_large_community: Union[
            Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity
        ]
        if isinstance(_set_large_community, Unset):
            set_large_community = UNSET
        else:
            set_large_community = BGPPolicyDefinitionsStatementActionsBgpActionsSetLargeCommunity.from_dict(
                _set_large_community
            )

        _set_as_path_prepend = d.pop("setAsPathPrepend", UNSET)
        set_as_path_prepend: Union[
            Unset, BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend
        ]
        if isinstance(_set_as_path_prepend, Unset):
            set_as_path_prepend = UNSET
        else:
            set_as_path_prepend = BGPPolicyDefinitionsStatementActionsBgpActionsSetAsPathPrepend.from_dict(
                _set_as_path_prepend
            )

        bgp_policy_definitions_statement_actions_bgp_actions = cls(
            set_med=set_med,
            set_next_hop=set_next_hop,
            set_local_perf=set_local_perf,
            set_community=set_community,
            set_ext_community=set_ext_community,
            set_large_community=set_large_community,
            set_as_path_prepend=set_as_path_prepend,
        )

        bgp_policy_definitions_statement_actions_bgp_actions.additional_properties = d
        return bgp_policy_definitions_statement_actions_bgp_actions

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
