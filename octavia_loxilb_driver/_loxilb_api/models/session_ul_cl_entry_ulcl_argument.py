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

T = TypeVar("T", bound="SessionUlClEntryUlclArgument")


@_attrs_define
class SessionUlClEntryUlclArgument:
    """
    Attributes:
        qfi (Union[Unset, int]): QFI number
        ulcl_ip (Union[Unset, str]): Access network IP address
    """

    qfi: Union[Unset, int] = UNSET
    ulcl_ip: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        qfi = self.qfi

        ulcl_ip = self.ulcl_ip

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if qfi is not UNSET:
            field_dict["qfi"] = qfi
        if ulcl_ip is not UNSET:
            field_dict["ulclIP"] = ulcl_ip

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        qfi = d.pop("qfi", UNSET)

        ulcl_ip = d.pop("ulclIP", UNSET)

        session_ul_cl_entry_ulcl_argument = cls(
            qfi=qfi,
            ulcl_ip=ulcl_ip,
        )

        session_ul_cl_entry_ulcl_argument.additional_properties = d
        return session_ul_cl_entry_ulcl_argument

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
