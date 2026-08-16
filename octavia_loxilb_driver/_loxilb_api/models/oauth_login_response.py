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

T = TypeVar("T", bound="OauthLoginResponse")


@_attrs_define
class OauthLoginResponse:
    """
    Attributes:
        id (Union[Unset, str]): The unique identifier for the authenticated user (e.g., Google user ID).
        token (Union[Unset, str]): The access token used for API requests. Typically expires after a short duration.
        refreshtoken (Union[Unset, str]): The refresh token used to obtain new access tokens once the current one
            expires.
        expiresin (Union[Unset, int]): The duration in seconds that the access token is valid for.
    """

    id: Union[Unset, str] = UNSET
    token: Union[Unset, str] = UNSET
    refreshtoken: Union[Unset, str] = UNSET
    expiresin: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        id = self.id

        token = self.token

        refreshtoken = self.refreshtoken

        expiresin = self.expiresin

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if id is not UNSET:
            field_dict["id"] = id
        if token is not UNSET:
            field_dict["token"] = token
        if refreshtoken is not UNSET:
            field_dict["refreshtoken"] = refreshtoken
        if expiresin is not UNSET:
            field_dict["expiresin"] = expiresin

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        id = d.pop("id", UNSET)

        token = d.pop("token", UNSET)

        refreshtoken = d.pop("refreshtoken", UNSET)

        expiresin = d.pop("expiresin", UNSET)

        oauth_login_response = cls(
            id=id,
            token=token,
            refreshtoken=refreshtoken,
            expiresin=expiresin,
        )

        oauth_login_response.additional_properties = d
        return oauth_login_response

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
