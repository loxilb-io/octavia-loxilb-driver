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
    from ..models.route_get_entry import RouteGetEntry


T = TypeVar("T", bound="GetConfigRouteAllResponse200")


@_attrs_define
class GetConfigRouteAllResponse200:
    """
    Attributes:
        route_attr (Union[Unset, List['RouteGetEntry']]):
    """

    route_attr: Union[Unset, List["RouteGetEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.route_get_entry import RouteGetEntry

        route_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.route_attr, Unset):
            route_attr = []
            for route_attr_item_data in self.route_attr:
                route_attr_item = route_attr_item_data.to_dict()
                route_attr.append(route_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if route_attr is not UNSET:
            field_dict["routeAttr"] = route_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.route_get_entry import RouteGetEntry

        d = src_dict.copy()
        route_attr = []
        _route_attr = d.pop("routeAttr", UNSET)
        for route_attr_item_data in _route_attr or []:
            route_attr_item = RouteGetEntry.from_dict(route_attr_item_data)

            route_attr.append(route_attr_item)

        get_config_route_all_response_200 = cls(
            route_attr=route_attr,
        )

        get_config_route_all_response_200.additional_properties = d
        return get_config_route_all_response_200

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
