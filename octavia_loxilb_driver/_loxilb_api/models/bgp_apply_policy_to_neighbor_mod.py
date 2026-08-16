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

from ..models.bgp_apply_policy_to_neighbor_mod_policy_type import (
    BGPApplyPolicyToNeighborModPolicyType,
)
from ..models.bgp_apply_policy_to_neighbor_mod_route_action import (
    BGPApplyPolicyToNeighborModRouteAction,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="BGPApplyPolicyToNeighborMod")


@_attrs_define
class BGPApplyPolicyToNeighborMod:
    """
    Attributes:
        ip_address (str): BGP Neighbor IP address
        policy_type (BGPApplyPolicyToNeighborModPolicyType):
        route_action (BGPApplyPolicyToNeighborModRouteAction):
        policies (Union[Unset, List[str]]):
    """

    ip_address: str
    policy_type: BGPApplyPolicyToNeighborModPolicyType
    route_action: BGPApplyPolicyToNeighborModRouteAction
    policies: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ip_address = self.ip_address

        policy_type = self.policy_type.value

        route_action = self.route_action.value

        policies: Union[Unset, List[str]] = UNSET
        if not isinstance(self.policies, Unset):
            policies = self.policies

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ipAddress": ip_address,
                "policyType": policy_type,
                "routeAction": route_action,
            }
        )
        if policies is not UNSET:
            field_dict["policies"] = policies

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ip_address = d.pop("ipAddress")

        policy_type = BGPApplyPolicyToNeighborModPolicyType(d.pop("policyType"))

        route_action = BGPApplyPolicyToNeighborModRouteAction(d.pop("routeAction"))

        policies = cast(List[str], d.pop("policies", UNSET))

        bgp_apply_policy_to_neighbor_mod = cls(
            ip_address=ip_address,
            policy_type=policy_type,
            route_action=route_action,
            policies=policies,
        )

        bgp_apply_policy_to_neighbor_mod.additional_properties = d
        return bgp_apply_policy_to_neighbor_mod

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
