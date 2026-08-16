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
    from ..models.bgp_policy_prefix import BGPPolicyPrefix


T = TypeVar("T", bound="BGPPolicyDefinedSetGetEntry")


@_attrs_define
class BGPPolicyDefinedSetGetEntry:
    """
    Attributes:
        name (str): BGP Defined set Entries
        prefix_list (Union[Unset, List['BGPPolicyPrefix']]):
        list_ (Union[Unset, List[str]]):
    """

    name: str
    prefix_list: Union[Unset, List["BGPPolicyPrefix"]] = UNSET
    list_: Union[Unset, List[str]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.bgp_policy_prefix import BGPPolicyPrefix

        name = self.name

        prefix_list: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.prefix_list, Unset):
            prefix_list = []
            for prefix_list_item_data in self.prefix_list:
                prefix_list_item = prefix_list_item_data.to_dict()
                prefix_list.append(prefix_list_item)

        list_: Union[Unset, List[str]] = UNSET
        if not isinstance(self.list_, Unset):
            list_ = self.list_

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "name": name,
            }
        )
        if prefix_list is not UNSET:
            field_dict["prefixList"] = prefix_list
        if list_ is not UNSET:
            field_dict["list"] = list_

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.bgp_policy_prefix import BGPPolicyPrefix

        d = src_dict.copy()
        name = d.pop("name")

        prefix_list = []
        _prefix_list = d.pop("prefixList", UNSET)
        for prefix_list_item_data in _prefix_list or []:
            prefix_list_item = BGPPolicyPrefix.from_dict(prefix_list_item_data)

            prefix_list.append(prefix_list_item)

        list_ = cast(List[str], d.pop("list", UNSET))

        bgp_policy_defined_set_get_entry = cls(
            name=name,
            prefix_list=prefix_list,
            list_=list_,
        )

        bgp_policy_defined_set_get_entry.additional_properties = d
        return bgp_policy_defined_set_get_entry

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
