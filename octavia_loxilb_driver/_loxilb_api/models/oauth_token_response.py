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

T = TypeVar("T", bound="OauthTokenResponse")


@_attrs_define
class OauthTokenResponse:
    """
    Attributes:
        token (Union[Unset, str]): The access token used for API requests. Typically expires after a short duration.
        expiresin (Union[Unset, int]): The duration in seconds that the access token is valid for.
    """

    token: Union[Unset, str] = UNSET
    expiresin: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        token = self.token

        expiresin = self.expiresin

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if token is not UNSET:
            field_dict["token"] = token
        if expiresin is not UNSET:
            field_dict["expiresin"] = expiresin

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        token = d.pop("token", UNSET)

        expiresin = d.pop("expiresin", UNSET)

        oauth_token_response = cls(
            token=token,
            expiresin=expiresin,
        )

        oauth_token_response.additional_properties = d
        return oauth_token_response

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
