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

T = TypeVar("T", bound="LbProcessedTrafficMetricsLbRuleInteractionPacketsItem")


@_attrs_define
class LbProcessedTrafficMetricsLbRuleInteractionPacketsItem:
    """
    Attributes:
        service (Union[Unset, str]):
        sip (Union[Unset, str]):
        dip (Union[Unset, str]):
        value (Union[Unset, float]):
    """

    service: Union[Unset, str] = UNSET
    sip: Union[Unset, str] = UNSET
    dip: Union[Unset, str] = UNSET
    value: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        service = self.service

        sip = self.sip

        dip = self.dip

        value = self.value

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if service is not UNSET:
            field_dict["service"] = service
        if sip is not UNSET:
            field_dict["sip"] = sip
        if dip is not UNSET:
            field_dict["dip"] = dip
        if value is not UNSET:
            field_dict["value"] = value

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        service = d.pop("service", UNSET)

        sip = d.pop("sip", UNSET)

        dip = d.pop("dip", UNSET)

        value = d.pop("value", UNSET)

        lb_processed_traffic_metrics_lb_rule_interaction_packets_item = cls(
            service=service,
            sip=sip,
            dip=dip,
            value=value,
        )

        lb_processed_traffic_metrics_lb_rule_interaction_packets_item.additional_properties = d
        return lb_processed_traffic_metrics_lb_rule_interaction_packets_item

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
