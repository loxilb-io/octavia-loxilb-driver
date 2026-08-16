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
    from ..models.ep_dist_traffic_metrics_additional_property_item import (
        EpDistTrafficMetricsAdditionalPropertyItem,
    )


T = TypeVar("T", bound="EpDistTrafficMetrics")


@_attrs_define
class EpDistTrafficMetrics:
    """ """

    additional_properties: Dict[
        str, List["EpDistTrafficMetricsAdditionalPropertyItem"]
    ] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.ep_dist_traffic_metrics_additional_property_item import (
            EpDistTrafficMetricsAdditionalPropertyItem,
        )

        field_dict: Dict[str, Any] = {}
        for prop_name, prop in self.additional_properties.items():
            field_dict[prop_name] = []
            for additional_property_item_data in prop:
                additional_property_item = additional_property_item_data.to_dict()
                field_dict[prop_name].append(additional_property_item)

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.ep_dist_traffic_metrics_additional_property_item import (
            EpDistTrafficMetricsAdditionalPropertyItem,
        )

        d = src_dict.copy()
        ep_dist_traffic_metrics = cls()

        additional_properties = {}
        for prop_name, prop_dict in d.items():
            additional_property = []
            _additional_property = prop_dict
            for additional_property_item_data in _additional_property:
                additional_property_item = (
                    EpDistTrafficMetricsAdditionalPropertyItem.from_dict(
                        additional_property_item_data
                    )
                )

                additional_property.append(additional_property_item)

            additional_properties[prop_name] = additional_property

        ep_dist_traffic_metrics.additional_properties = additional_properties
        return ep_dist_traffic_metrics

    @property
    def additional_keys(self) -> List[str]:
        return list(self.additional_properties.keys())

    def __getitem__(
        self, key: str
    ) -> List["EpDistTrafficMetricsAdditionalPropertyItem"]:
        return self.additional_properties[key]

    def __setitem__(
        self, key: str, value: List["EpDistTrafficMetricsAdditionalPropertyItem"]
    ) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
