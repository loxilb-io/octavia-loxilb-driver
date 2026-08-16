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

T = TypeVar("T", bound="Error")


@_attrs_define
class Error:
    """
    Attributes:
        code (Union[Unset, int]):
        sub_code (Union[Unset, int]):
        message (Union[Unset, str]):
        fields (Union[Unset, List[str]]):
        details (Union[Unset, str]):
        result (Union[Unset, str]):
    """

    code: Union[Unset, int] = UNSET
    sub_code: Union[Unset, int] = UNSET
    message: Union[Unset, str] = UNSET
    fields: Union[Unset, List[str]] = UNSET
    details: Union[Unset, str] = UNSET
    result: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        code = self.code

        sub_code = self.sub_code

        message = self.message

        fields: Union[Unset, List[str]] = UNSET
        if not isinstance(self.fields, Unset):
            fields = self.fields

        details = self.details

        result = self.result

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if code is not UNSET:
            field_dict["code"] = code
        if sub_code is not UNSET:
            field_dict["sub-code"] = sub_code
        if message is not UNSET:
            field_dict["message"] = message
        if fields is not UNSET:
            field_dict["fields"] = fields
        if details is not UNSET:
            field_dict["details"] = details
        if result is not UNSET:
            field_dict["result"] = result

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        code = d.pop("code", UNSET)

        sub_code = d.pop("sub-code", UNSET)

        message = d.pop("message", UNSET)

        fields = cast(List[str], d.pop("fields", UNSET))

        details = d.pop("details", UNSET)

        result = d.pop("result", UNSET)

        error = cls(
            code=code,
            sub_code=sub_code,
            message=message,
            fields=fields,
            details=details,
            result=result,
        )

        error.additional_properties = d
        return error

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
