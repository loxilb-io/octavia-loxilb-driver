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
    from ..models.error_count_metrics_total_errors_per_service_item import (
        ErrorCountMetricsTotalErrorsPerServiceItem,
    )


T = TypeVar("T", bound="ErrorCountMetrics")


@_attrs_define
class ErrorCountMetrics:
    """
    Attributes:
        total_errors (Union[Unset, float]):
        total_errors_per_service (Union[Unset, List['ErrorCountMetricsTotalErrorsPerServiceItem']]):
    """

    total_errors: Union[Unset, float] = UNSET
    total_errors_per_service: Union[
        Unset, List["ErrorCountMetricsTotalErrorsPerServiceItem"]
    ] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.error_count_metrics_total_errors_per_service_item import (
            ErrorCountMetricsTotalErrorsPerServiceItem,
        )

        total_errors = self.total_errors

        total_errors_per_service: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.total_errors_per_service, Unset):
            total_errors_per_service = []
            for total_errors_per_service_item_data in self.total_errors_per_service:
                total_errors_per_service_item = (
                    total_errors_per_service_item_data.to_dict()
                )
                total_errors_per_service.append(total_errors_per_service_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if total_errors is not UNSET:
            field_dict["total_errors"] = total_errors
        if total_errors_per_service is not UNSET:
            field_dict["total_errors_per_service"] = total_errors_per_service

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.error_count_metrics_total_errors_per_service_item import (
            ErrorCountMetricsTotalErrorsPerServiceItem,
        )

        d = src_dict.copy()
        total_errors = d.pop("total_errors", UNSET)

        total_errors_per_service = []
        _total_errors_per_service = d.pop("total_errors_per_service", UNSET)
        for total_errors_per_service_item_data in _total_errors_per_service or []:
            total_errors_per_service_item = (
                ErrorCountMetricsTotalErrorsPerServiceItem.from_dict(
                    total_errors_per_service_item_data
                )
            )

            total_errors_per_service.append(total_errors_per_service_item)

        error_count_metrics = cls(
            total_errors=total_errors,
            total_errors_per_service=total_errors_per_service,
        )

        error_count_metrics.additional_properties = d
        return error_count_metrics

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
