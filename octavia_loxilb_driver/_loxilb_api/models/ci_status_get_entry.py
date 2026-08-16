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

T = TypeVar("T", bound="CIStatusGetEntry")


@_attrs_define
class CIStatusGetEntry:
    """
    Attributes:
        sync (int): Sync - sync state
        instance (Union[Unset, str]): Instance name
        state (Union[Unset, str]): Current Cluster Instance State
        vip (Union[Unset, str]): Instance Virtual IP address
    """

    sync: int
    instance: Union[Unset, str] = UNSET
    state: Union[Unset, str] = UNSET
    vip: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        sync = self.sync

        instance = self.instance

        state = self.state

        vip = self.vip

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "sync": sync,
            }
        )
        if instance is not UNSET:
            field_dict["instance"] = instance
        if state is not UNSET:
            field_dict["state"] = state
        if vip is not UNSET:
            field_dict["vip"] = vip

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        sync = d.pop("sync")

        instance = d.pop("instance", UNSET)

        state = d.pop("state", UNSET)

        vip = d.pop("vip", UNSET)

        ci_status_get_entry = cls(
            sync=sync,
            instance=instance,
            state=state,
            vip=vip,
        )

        ci_status_get_entry.additional_properties = d
        return ci_status_get_entry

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
