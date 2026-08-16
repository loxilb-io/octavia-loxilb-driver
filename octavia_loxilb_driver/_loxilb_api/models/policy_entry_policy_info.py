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

from ..models.policy_entry_policy_info_type import PolicyEntryPolicyInfoType
from ..types import UNSET, Unset

T = TypeVar("T", bound="PolicyEntryPolicyInfo")


@_attrs_define
class PolicyEntryPolicyInfo:
    """
    Attributes:
        type (Union[Unset, PolicyEntryPolicyInfoType]): policy type(0-TrTCM, 1-SrTCM)
        color_aware (Union[Unset, bool]): Policy color for QoS
        committed_info_rate (Union[Unset, int]): policy type
        peak_info_rate (Union[Unset, int]): policy type
        committed_blk_size (Union[Unset, int]): policy type
        excess_blk_size (Union[Unset, int]): policy type
    """

    type: Union[Unset, PolicyEntryPolicyInfoType] = UNSET
    color_aware: Union[Unset, bool] = UNSET
    committed_info_rate: Union[Unset, int] = UNSET
    peak_info_rate: Union[Unset, int] = UNSET
    committed_blk_size: Union[Unset, int] = UNSET
    excess_blk_size: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        type: Union[Unset, int] = UNSET
        if not isinstance(self.type, Unset):
            type = self.type.value

        color_aware = self.color_aware

        committed_info_rate = self.committed_info_rate

        peak_info_rate = self.peak_info_rate

        committed_blk_size = self.committed_blk_size

        excess_blk_size = self.excess_blk_size

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if type is not UNSET:
            field_dict["type"] = type
        if color_aware is not UNSET:
            field_dict["colorAware"] = color_aware
        if committed_info_rate is not UNSET:
            field_dict["committedInfoRate"] = committed_info_rate
        if peak_info_rate is not UNSET:
            field_dict["peakInfoRate"] = peak_info_rate
        if committed_blk_size is not UNSET:
            field_dict["committedBlkSize"] = committed_blk_size
        if excess_blk_size is not UNSET:
            field_dict["excessBlkSize"] = excess_blk_size

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        _type = d.pop("type", UNSET)
        type: Union[Unset, PolicyEntryPolicyInfoType]
        if isinstance(_type, Unset):
            type = UNSET
        else:
            type = PolicyEntryPolicyInfoType(_type)

        color_aware = d.pop("colorAware", UNSET)

        committed_info_rate = d.pop("committedInfoRate", UNSET)

        peak_info_rate = d.pop("peakInfoRate", UNSET)

        committed_blk_size = d.pop("committedBlkSize", UNSET)

        excess_blk_size = d.pop("excessBlkSize", UNSET)

        policy_entry_policy_info = cls(
            type=type,
            color_aware=color_aware,
            committed_info_rate=committed_info_rate,
            peak_info_rate=peak_info_rate,
            committed_blk_size=committed_blk_size,
            excess_blk_size=excess_blk_size,
        )

        policy_entry_policy_info.additional_properties = d
        return policy_entry_policy_info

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
