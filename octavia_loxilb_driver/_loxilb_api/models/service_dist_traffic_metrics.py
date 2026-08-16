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
    from ..models.service_dist_traffic_metrics_additional_property import (
        ServiceDistTrafficMetricsAdditionalProperty,
    )


T = TypeVar("T", bound="ServiceDistTrafficMetrics")


@_attrs_define
class ServiceDistTrafficMetrics:
    """ """

    additional_properties: Dict[str, "ServiceDistTrafficMetricsAdditionalProperty"] = (
        _attrs_field(init=False, factory=dict)
    )

    def to_dict(self) -> Dict[str, Any]:
        from ..models.service_dist_traffic_metrics_additional_property import (
            ServiceDistTrafficMetricsAdditionalProperty,
        )

        field_dict: Dict[str, Any] = {}
        for prop_name, prop in self.additional_properties.items():
            field_dict[prop_name] = prop.to_dict()

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.service_dist_traffic_metrics_additional_property import (
            ServiceDistTrafficMetricsAdditionalProperty,
        )

        d = src_dict.copy()
        service_dist_traffic_metrics = cls()

        additional_properties = {}
        for prop_name, prop_dict in d.items():
            additional_property = ServiceDistTrafficMetricsAdditionalProperty.from_dict(
                prop_dict
            )

            additional_properties[prop_name] = additional_property

        service_dist_traffic_metrics.additional_properties = additional_properties
        return service_dist_traffic_metrics

    @property
    def additional_keys(self) -> List[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> "ServiceDistTrafficMetricsAdditionalProperty":
        return self.additional_properties[key]

    def __setitem__(
        self, key: str, value: "ServiceDistTrafficMetricsAdditionalProperty"
    ) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
