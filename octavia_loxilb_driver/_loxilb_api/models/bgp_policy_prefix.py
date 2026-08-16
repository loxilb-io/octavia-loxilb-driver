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

T = TypeVar("T", bound="BGPPolicyPrefix")


@_attrs_define
class BGPPolicyPrefix:
    """
    Attributes:
        ip_prefix (Union[Unset, str]): BGP Neighbor IP address
        masklength_range (Union[Unset, str]): Remote AS number
    """

    ip_prefix: Union[Unset, str] = UNSET
    masklength_range: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        ip_prefix = self.ip_prefix

        masklength_range = self.masklength_range

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if ip_prefix is not UNSET:
            field_dict["ipPrefix"] = ip_prefix
        if masklength_range is not UNSET:
            field_dict["masklengthRange"] = masklength_range

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        ip_prefix = d.pop("ipPrefix", UNSET)

        masklength_range = d.pop("masklengthRange", UNSET)

        bgp_policy_prefix = cls(
            ip_prefix=ip_prefix,
            masklength_range=masklength_range,
        )

        bgp_policy_prefix.additional_properties = d
        return bgp_policy_prefix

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
