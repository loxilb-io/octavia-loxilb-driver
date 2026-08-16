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
    from ..models.session_ul_cl_entry_ulcl_argument import SessionUlClEntryUlclArgument


T = TypeVar("T", bound="SessionUlClEntry")


@_attrs_define
class SessionUlClEntry:
    """
    Attributes:
        ulcl_ident (str): IP address and netmask
        ulcl_argument (Union[Unset, SessionUlClEntryUlclArgument]):
    """

    ulcl_ident: str
    ulcl_argument: Union[Unset, "SessionUlClEntryUlclArgument"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.session_ul_cl_entry_ulcl_argument import (
            SessionUlClEntryUlclArgument,
        )

        ulcl_ident = self.ulcl_ident

        ulcl_argument: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.ulcl_argument, Unset):
            ulcl_argument = self.ulcl_argument.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ulclIdent": ulcl_ident,
            }
        )
        if ulcl_argument is not UNSET:
            field_dict["ulclArgument"] = ulcl_argument

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.session_ul_cl_entry_ulcl_argument import (
            SessionUlClEntryUlclArgument,
        )

        d = src_dict.copy()
        ulcl_ident = d.pop("ulclIdent")

        _ulcl_argument = d.pop("ulclArgument", UNSET)
        ulcl_argument: Union[Unset, SessionUlClEntryUlclArgument]
        if isinstance(_ulcl_argument, Unset):
            ulcl_argument = UNSET
        else:
            ulcl_argument = SessionUlClEntryUlclArgument.from_dict(_ulcl_argument)

        session_ul_cl_entry = cls(
            ulcl_ident=ulcl_ident,
            ulcl_argument=ulcl_argument,
        )

        session_ul_cl_entry.additional_properties = d
        return session_ul_cl_entry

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
