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
    from ..models.lb_processed_traffic_metrics_lb_rule_interaction_bytes_item import (
        LbProcessedTrafficMetricsLbRuleInteractionBytesItem,
    )
    from ..models.lb_processed_traffic_metrics_lb_rule_interaction_packets_item import (
        LbProcessedTrafficMetricsLbRuleInteractionPacketsItem,
    )


T = TypeVar("T", bound="LbProcessedTrafficMetrics")


@_attrs_define
class LbProcessedTrafficMetrics:
    """
    Attributes:
        lb_rule_interaction_bytes (Union[Unset, List['LbProcessedTrafficMetricsLbRuleInteractionBytesItem']]):
        lb_rule_interaction_packets (Union[Unset, List['LbProcessedTrafficMetricsLbRuleInteractionPacketsItem']]):
    """

    lb_rule_interaction_bytes: Union[
        Unset, List["LbProcessedTrafficMetricsLbRuleInteractionBytesItem"]
    ] = UNSET
    lb_rule_interaction_packets: Union[
        Unset, List["LbProcessedTrafficMetricsLbRuleInteractionPacketsItem"]
    ] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.lb_processed_traffic_metrics_lb_rule_interaction_bytes_item import (
            LbProcessedTrafficMetricsLbRuleInteractionBytesItem,
        )
        from ..models.lb_processed_traffic_metrics_lb_rule_interaction_packets_item import (
            LbProcessedTrafficMetricsLbRuleInteractionPacketsItem,
        )

        lb_rule_interaction_bytes: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.lb_rule_interaction_bytes, Unset):
            lb_rule_interaction_bytes = []
            for lb_rule_interaction_bytes_item_data in self.lb_rule_interaction_bytes:
                lb_rule_interaction_bytes_item = (
                    lb_rule_interaction_bytes_item_data.to_dict()
                )
                lb_rule_interaction_bytes.append(lb_rule_interaction_bytes_item)

        lb_rule_interaction_packets: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.lb_rule_interaction_packets, Unset):
            lb_rule_interaction_packets = []
            for (
                lb_rule_interaction_packets_item_data
            ) in self.lb_rule_interaction_packets:
                lb_rule_interaction_packets_item = (
                    lb_rule_interaction_packets_item_data.to_dict()
                )
                lb_rule_interaction_packets.append(lb_rule_interaction_packets_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if lb_rule_interaction_bytes is not UNSET:
            field_dict["lb_rule_interaction_bytes"] = lb_rule_interaction_bytes
        if lb_rule_interaction_packets is not UNSET:
            field_dict["lb_rule_interaction_packets"] = lb_rule_interaction_packets

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.lb_processed_traffic_metrics_lb_rule_interaction_bytes_item import (
            LbProcessedTrafficMetricsLbRuleInteractionBytesItem,
        )
        from ..models.lb_processed_traffic_metrics_lb_rule_interaction_packets_item import (
            LbProcessedTrafficMetricsLbRuleInteractionPacketsItem,
        )

        d = src_dict.copy()
        lb_rule_interaction_bytes = []
        _lb_rule_interaction_bytes = d.pop("lb_rule_interaction_bytes", UNSET)
        for lb_rule_interaction_bytes_item_data in _lb_rule_interaction_bytes or []:
            lb_rule_interaction_bytes_item = (
                LbProcessedTrafficMetricsLbRuleInteractionBytesItem.from_dict(
                    lb_rule_interaction_bytes_item_data
                )
            )

            lb_rule_interaction_bytes.append(lb_rule_interaction_bytes_item)

        lb_rule_interaction_packets = []
        _lb_rule_interaction_packets = d.pop("lb_rule_interaction_packets", UNSET)
        for lb_rule_interaction_packets_item_data in _lb_rule_interaction_packets or []:
            lb_rule_interaction_packets_item = (
                LbProcessedTrafficMetricsLbRuleInteractionPacketsItem.from_dict(
                    lb_rule_interaction_packets_item_data
                )
            )

            lb_rule_interaction_packets.append(lb_rule_interaction_packets_item)

        lb_processed_traffic_metrics = cls(
            lb_rule_interaction_bytes=lb_rule_interaction_bytes,
            lb_rule_interaction_packets=lb_rule_interaction_packets,
        )

        lb_processed_traffic_metrics.additional_properties = d
        return lb_processed_traffic_metrics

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
