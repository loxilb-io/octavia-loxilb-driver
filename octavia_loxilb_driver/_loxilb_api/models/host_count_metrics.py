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

T = TypeVar("T", bound="HostCountMetrics")


@_attrs_define
class HostCountMetrics:
    """
    Attributes:
        healthy_host_count (Union[Unset, float]):
        unhealthy_host_count (Union[Unset, float]):
    """

    healthy_host_count: Union[Unset, float] = UNSET
    unhealthy_host_count: Union[Unset, float] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        healthy_host_count = self.healthy_host_count

        unhealthy_host_count = self.unhealthy_host_count

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if healthy_host_count is not UNSET:
            field_dict["healthy_host_count"] = healthy_host_count
        if unhealthy_host_count is not UNSET:
            field_dict["unhealthy_host_count"] = unhealthy_host_count

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        healthy_host_count = d.pop("healthy_host_count", UNSET)

        unhealthy_host_count = d.pop("unhealthy_host_count", UNSET)

        host_count_metrics = cls(
            healthy_host_count=healthy_host_count,
            unhealthy_host_count=unhealthy_host_count,
        )

        host_count_metrics.additional_properties = d
        return host_count_metrics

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
