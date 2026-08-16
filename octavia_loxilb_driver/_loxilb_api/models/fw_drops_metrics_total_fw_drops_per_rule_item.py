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

T = TypeVar("T", bound="FwDropsMetricsTotalFwDropsPerRuleItem")


@_attrs_define
class FwDropsMetricsTotalFwDropsPerRuleItem:
    """
    Attributes:
        fw_rule (Union[Unset, str]):
        value (Union[Unset, float]):
    """

    fw_rule: Union[Unset, str] = UNSET
    value: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        fw_rule = self.fw_rule

        value = self.value

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if fw_rule is not UNSET:
            field_dict["fw_rule"] = fw_rule
        if value is not UNSET:
            field_dict["value"] = value

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        fw_rule = d.pop("fw_rule", UNSET)

        value = d.pop("value", UNSET)

        fw_drops_metrics_total_fw_drops_per_rule_item = cls(
            fw_rule=fw_rule,
            value=value,
        )

        fw_drops_metrics_total_fw_drops_per_rule_item.additional_properties = d
        return fw_drops_metrics_total_fw_drops_per_rule_item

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
