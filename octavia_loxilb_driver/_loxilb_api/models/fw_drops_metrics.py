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
    from ..models.fw_drops_metrics_total_fw_drops_per_rule_item import (
        FwDropsMetricsTotalFwDropsPerRuleItem,
    )


T = TypeVar("T", bound="FwDropsMetrics")


@_attrs_define
class FwDropsMetrics:
    """
    Attributes:
        total_fw_drops (Union[Unset, float]):
        total_fw_drops_per_rule (Union[Unset, List['FwDropsMetricsTotalFwDropsPerRuleItem']]):
    """

    total_fw_drops: Union[Unset, float] = UNSET
    total_fw_drops_per_rule: Union[
        Unset, List["FwDropsMetricsTotalFwDropsPerRuleItem"]
    ] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.fw_drops_metrics_total_fw_drops_per_rule_item import (
            FwDropsMetricsTotalFwDropsPerRuleItem,
        )

        total_fw_drops = self.total_fw_drops

        total_fw_drops_per_rule: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.total_fw_drops_per_rule, Unset):
            total_fw_drops_per_rule = []
            for total_fw_drops_per_rule_item_data in self.total_fw_drops_per_rule:
                total_fw_drops_per_rule_item = (
                    total_fw_drops_per_rule_item_data.to_dict()
                )
                total_fw_drops_per_rule.append(total_fw_drops_per_rule_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if total_fw_drops is not UNSET:
            field_dict["total_fw_drops"] = total_fw_drops
        if total_fw_drops_per_rule is not UNSET:
            field_dict["total_fw_drops_per_rule"] = total_fw_drops_per_rule

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.fw_drops_metrics_total_fw_drops_per_rule_item import (
            FwDropsMetricsTotalFwDropsPerRuleItem,
        )

        d = src_dict.copy()
        total_fw_drops = d.pop("total_fw_drops", UNSET)

        total_fw_drops_per_rule = []
        _total_fw_drops_per_rule = d.pop("total_fw_drops_per_rule", UNSET)
        for total_fw_drops_per_rule_item_data in _total_fw_drops_per_rule or []:
            total_fw_drops_per_rule_item = (
                FwDropsMetricsTotalFwDropsPerRuleItem.from_dict(
                    total_fw_drops_per_rule_item_data
                )
            )

            total_fw_drops_per_rule.append(total_fw_drops_per_rule_item)

        fw_drops_metrics = cls(
            total_fw_drops=total_fw_drops,
            total_fw_drops_per_rule=total_fw_drops_per_rule,
        )

        fw_drops_metrics.additional_properties = d
        return fw_drops_metrics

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
