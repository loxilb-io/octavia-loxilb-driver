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
    from ..models.neighbor_entry import NeighborEntry


T = TypeVar("T", bound="GetConfigNeighborAllResponse200")


@_attrs_define
class GetConfigNeighborAllResponse200:
    """
    Attributes:
        neighbor_attr (Union[Unset, List['NeighborEntry']]):
    """

    neighbor_attr: Union[Unset, List["NeighborEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.neighbor_entry import NeighborEntry

        neighbor_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.neighbor_attr, Unset):
            neighbor_attr = []
            for neighbor_attr_item_data in self.neighbor_attr:
                neighbor_attr_item = neighbor_attr_item_data.to_dict()
                neighbor_attr.append(neighbor_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if neighbor_attr is not UNSET:
            field_dict["neighborAttr"] = neighbor_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.neighbor_entry import NeighborEntry

        d = src_dict.copy()
        neighbor_attr = []
        _neighbor_attr = d.pop("neighborAttr", UNSET)
        for neighbor_attr_item_data in _neighbor_attr or []:
            neighbor_attr_item = NeighborEntry.from_dict(neighbor_attr_item_data)

            neighbor_attr.append(neighbor_attr_item)

        get_config_neighbor_all_response_200 = cls(
            neighbor_attr=neighbor_attr,
        )

        get_config_neighbor_all_response_200.additional_properties = d
        return get_config_neighbor_all_response_200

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
