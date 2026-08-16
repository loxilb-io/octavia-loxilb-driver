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
    from ..models.vlan_get_entry_vlan_statistic import VlanGetEntryVlanStatistic
    from ..models.vlan_member_entry import VlanMemberEntry


T = TypeVar("T", bound="VlanGetEntry")


@_attrs_define
class VlanGetEntry:
    """
    Attributes:
        vid (Union[Unset, int]): Vlan ID
        dev (Union[Unset, str]): Interface device name
        member (Union[Unset, List['VlanMemberEntry']]):
        vlan_statistic (Union[Unset, VlanGetEntryVlanStatistic]):
    """

    vid: Union[Unset, int] = UNSET
    dev: Union[Unset, str] = UNSET
    member: Union[Unset, List["VlanMemberEntry"]] = UNSET
    vlan_statistic: Union[Unset, "VlanGetEntryVlanStatistic"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.vlan_get_entry_vlan_statistic import VlanGetEntryVlanStatistic
        from ..models.vlan_member_entry import VlanMemberEntry

        vid = self.vid

        dev = self.dev

        member: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.member, Unset):
            member = []
            for member_item_data in self.member:
                member_item = member_item_data.to_dict()
                member.append(member_item)

        vlan_statistic: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.vlan_statistic, Unset):
            vlan_statistic = self.vlan_statistic.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if vid is not UNSET:
            field_dict["vid"] = vid
        if dev is not UNSET:
            field_dict["dev"] = dev
        if member is not UNSET:
            field_dict["member"] = member
        if vlan_statistic is not UNSET:
            field_dict["vlanStatistic"] = vlan_statistic

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.vlan_get_entry_vlan_statistic import VlanGetEntryVlanStatistic
        from ..models.vlan_member_entry import VlanMemberEntry

        d = src_dict.copy()
        vid = d.pop("vid", UNSET)

        dev = d.pop("dev", UNSET)

        member = []
        _member = d.pop("member", UNSET)
        for member_item_data in _member or []:
            member_item = VlanMemberEntry.from_dict(member_item_data)

            member.append(member_item)

        _vlan_statistic = d.pop("vlanStatistic", UNSET)
        vlan_statistic: Union[Unset, VlanGetEntryVlanStatistic]
        if isinstance(_vlan_statistic, Unset):
            vlan_statistic = UNSET
        else:
            vlan_statistic = VlanGetEntryVlanStatistic.from_dict(_vlan_statistic)

        vlan_get_entry = cls(
            vid=vid,
            dev=dev,
            member=member,
            vlan_statistic=vlan_statistic,
        )

        vlan_get_entry.additional_properties = d
        return vlan_get_entry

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
