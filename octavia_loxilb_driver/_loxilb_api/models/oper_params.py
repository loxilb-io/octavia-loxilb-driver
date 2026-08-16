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
)

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.oper_params_log_level import OperParamsLogLevel
from ..types import UNSET, Unset

T = TypeVar("T", bound="OperParams")


@_attrs_define
class OperParams:
    """
    Attributes:
        log_level (OperParamsLogLevel): Set level to trace,debug,info,error,warning,notice,critical,emergency,alert
    """

    log_level: OperParamsLogLevel
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        log_level = self.log_level.value

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "logLevel": log_level,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        log_level = OperParamsLogLevel(d.pop("logLevel"))

        oper_params = cls(
            log_level=log_level,
        )

        oper_params.additional_properties = d
        return oper_params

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
