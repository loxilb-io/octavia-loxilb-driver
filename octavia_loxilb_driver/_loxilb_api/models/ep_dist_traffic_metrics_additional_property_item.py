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

T = TypeVar("T", bound="EpDistTrafficMetricsAdditionalPropertyItem")


@_attrs_define
class EpDistTrafficMetricsAdditionalPropertyItem:
    """
    Attributes:
        dip (Union[Unset, str]):
        value (Union[Unset, float]):
        ratio (Union[Unset, float]):
    """

    dip: Union[Unset, str] = UNSET
    value: Union[Unset, float] = UNSET
    ratio: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        dip = self.dip

        value = self.value

        ratio = self.ratio

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if dip is not UNSET:
            field_dict["dip"] = dip
        if value is not UNSET:
            field_dict["value"] = value
        if ratio is not UNSET:
            field_dict["ratio"] = ratio

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        dip = d.pop("dip", UNSET)

        value = d.pop("value", UNSET)

        ratio = d.pop("ratio", UNSET)

        ep_dist_traffic_metrics_additional_property_item = cls(
            dip=dip,
            value=value,
            ratio=ratio,
        )

        ep_dist_traffic_metrics_additional_property_item.additional_properties = d
        return ep_dist_traffic_metrics_additional_property_item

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
