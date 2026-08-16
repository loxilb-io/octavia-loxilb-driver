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
    from ..models.bgp_policy_definitions_statement_actions_bgp_actions import (
        BGPPolicyDefinitionsStatementActionsBgpActions,
    )


T = TypeVar("T", bound="BGPPolicyDefinitionsStatementActions")


@_attrs_define
class BGPPolicyDefinitionsStatementActions:
    """
    Attributes:
        route_disposition (Union[Unset, str]):
        bgp_actions (Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActions]):
    """

    route_disposition: Union[Unset, str] = UNSET
    bgp_actions: Union[Unset, "BGPPolicyDefinitionsStatementActionsBgpActions"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions import (
            BGPPolicyDefinitionsStatementActionsBgpActions,
        )

        route_disposition = self.route_disposition

        bgp_actions: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.bgp_actions, Unset):
            bgp_actions = self.bgp_actions.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if route_disposition is not UNSET:
            field_dict["routeDisposition"] = route_disposition
        if bgp_actions is not UNSET:
            field_dict["bgpActions"] = bgp_actions

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_definitions_statement_actions_bgp_actions import (
            BGPPolicyDefinitionsStatementActionsBgpActions,
        )

        d = src_dict.copy()
        route_disposition = d.pop("routeDisposition", UNSET)

        _bgp_actions = d.pop("bgpActions", UNSET)
        bgp_actions: Union[Unset, BGPPolicyDefinitionsStatementActionsBgpActions]
        if isinstance(_bgp_actions, Unset):
            bgp_actions = UNSET
        else:
            bgp_actions = BGPPolicyDefinitionsStatementActionsBgpActions.from_dict(
                _bgp_actions
            )

        bgp_policy_definitions_statement_actions = cls(
            route_disposition=route_disposition,
            bgp_actions=bgp_actions,
        )

        bgp_policy_definitions_statement_actions.additional_properties = d
        return bgp_policy_definitions_statement_actions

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
