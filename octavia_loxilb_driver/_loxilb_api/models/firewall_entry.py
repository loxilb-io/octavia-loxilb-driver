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
    cast,
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.firewall_option_entry import FirewallOptionEntry
    from ..models.firewall_rule_entry import FirewallRuleEntry


T = TypeVar("T", bound="FirewallEntry")


@_attrs_define
class FirewallEntry:
    """
    Attributes:
        rule_arguments (FirewallRuleEntry):
        opts (FirewallOptionEntry):
    """

    rule_arguments: "FirewallRuleEntry"
    opts: "FirewallOptionEntry"
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.firewall_option_entry import FirewallOptionEntry
        from ..models.firewall_rule_entry import FirewallRuleEntry

        rule_arguments = self.rule_arguments.to_dict()

        opts = self.opts.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ruleArguments": rule_arguments,
                "opts": opts,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.firewall_option_entry import FirewallOptionEntry
        from ..models.firewall_rule_entry import FirewallRuleEntry

        d = src_dict.copy()
        rule_arguments = FirewallRuleEntry.from_dict(d.pop("ruleArguments"))

        opts = FirewallOptionEntry.from_dict(d.pop("opts"))

        firewall_entry = cls(
            rule_arguments=rule_arguments,
            opts=opts,
        )

        firewall_entry.additional_properties = d
        return firewall_entry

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
