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
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.policy_entry_target_object_attachment import (
    PolicyEntryTargetObjectAttachment,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="PolicyEntryTargetObject")


@_attrs_define
class PolicyEntryTargetObject:
    """
    Attributes:
        attachment (PolicyEntryTargetObjectAttachment): Target Attachment(0-RuleName, 1-PortName)
        pol_obj_name (str): Target Names
    """

    attachment: PolicyEntryTargetObjectAttachment
    pol_obj_name: str
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        attachment = self.attachment.value

        pol_obj_name = self.pol_obj_name

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "attachment": attachment,
                "polObjName": pol_obj_name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        attachment = PolicyEntryTargetObjectAttachment(d.pop("attachment"))

        pol_obj_name = d.pop("polObjName")

        policy_entry_target_object = cls(
            attachment=attachment,
            pol_obj_name=pol_obj_name,
        )

        policy_entry_target_object.additional_properties = d
        return policy_entry_target_object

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
