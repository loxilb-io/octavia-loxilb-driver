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
    from ..models.bgp_neigh_get_entry import BGPNeighGetEntry


T = TypeVar("T", bound="GetConfigBgpNeighAllResponse200")


@_attrs_define
class GetConfigBgpNeighAllResponse200:
    """
    Attributes:
        bgp_nei_attr (Union[Unset, List['BGPNeighGetEntry']]):
    """

    bgp_nei_attr: Union[Unset, List["BGPNeighGetEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_neigh_get_entry import BGPNeighGetEntry

        bgp_nei_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.bgp_nei_attr, Unset):
            bgp_nei_attr = []
            for bgp_nei_attr_item_data in self.bgp_nei_attr:
                bgp_nei_attr_item = bgp_nei_attr_item_data.to_dict()
                bgp_nei_attr.append(bgp_nei_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if bgp_nei_attr is not UNSET:
            field_dict["bgpNeiAttr"] = bgp_nei_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_neigh_get_entry import BGPNeighGetEntry

        d = src_dict.copy()
        bgp_nei_attr = []
        _bgp_nei_attr = d.pop("bgpNeiAttr", UNSET)
        for bgp_nei_attr_item_data in _bgp_nei_attr or []:
            bgp_nei_attr_item = BGPNeighGetEntry.from_dict(bgp_nei_attr_item_data)

            bgp_nei_attr.append(bgp_nei_attr_item)

        get_config_bgp_neigh_all_response_200 = cls(
            bgp_nei_attr=bgp_nei_attr,
        )

        get_config_bgp_neigh_all_response_200.additional_properties = d
        return get_config_bgp_neigh_all_response_200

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
