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
    from ..models.policy_entry_policy_info import PolicyEntryPolicyInfo
    from ..models.policy_entry_target_object import PolicyEntryTargetObject


T = TypeVar("T", bound="PolicyEntry")


@_attrs_define
class PolicyEntry:
    """
    Attributes:
        policy_ident (str): Policy name
        target_object (PolicyEntryTargetObject):
        policy_info (Union[Unset, PolicyEntryPolicyInfo]):
    """

    policy_ident: str
    target_object: "PolicyEntryTargetObject"
    policy_info: Union[Unset, "PolicyEntryPolicyInfo"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.policy_entry_policy_info import PolicyEntryPolicyInfo
        from ..models.policy_entry_target_object import PolicyEntryTargetObject

        policy_ident = self.policy_ident

        target_object = self.target_object.to_dict()

        policy_info: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.policy_info, Unset):
            policy_info = self.policy_info.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "policyIdent": policy_ident,
                "targetObject": target_object,
            }
        )
        if policy_info is not UNSET:
            field_dict["policyInfo"] = policy_info

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.policy_entry_policy_info import PolicyEntryPolicyInfo
        from ..models.policy_entry_target_object import PolicyEntryTargetObject

        d = src_dict.copy()
        policy_ident = d.pop("policyIdent")

        target_object = PolicyEntryTargetObject.from_dict(d.pop("targetObject"))

        _policy_info = d.pop("policyInfo", UNSET)
        policy_info: Union[Unset, PolicyEntryPolicyInfo]
        if isinstance(_policy_info, Unset):
            policy_info = UNSET
        else:
            policy_info = PolicyEntryPolicyInfo.from_dict(_policy_info)

        policy_entry = cls(
            policy_ident=policy_ident,
            target_object=target_object,
            policy_info=policy_info,
        )

        policy_entry.additional_properties = d
        return policy_entry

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
