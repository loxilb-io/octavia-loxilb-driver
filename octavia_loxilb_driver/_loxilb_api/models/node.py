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

T = TypeVar("T", bound="Node")


@_attrs_define
class Node:
    """
    Attributes:
        id (Union[Unset, str]):
        title (Union[Unset, str]):
        subtitle (Union[Unset, str]):
        mainstat (Union[Unset, float]):
        secondarystat (Union[Unset, float]):
        color (Union[Unset, str]):
        icon (Union[Unset, str]):
        node_radius (Union[Unset, int]):
    """

    id: Union[Unset, str] = UNSET
    title: Union[Unset, str] = UNSET
    subtitle: Union[Unset, str] = UNSET
    mainstat: Union[Unset, float] = UNSET
    secondarystat: Union[Unset, float] = UNSET
    color: Union[Unset, str] = UNSET
    icon: Union[Unset, str] = UNSET
    node_radius: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        id = self.id

        title = self.title

        subtitle = self.subtitle

        mainstat = self.mainstat

        secondarystat = self.secondarystat

        color = self.color

        icon = self.icon

        node_radius = self.node_radius

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if id is not UNSET:
            field_dict["id"] = id
        if title is not UNSET:
            field_dict["title"] = title
        if subtitle is not UNSET:
            field_dict["subtitle"] = subtitle
        if mainstat is not UNSET:
            field_dict["mainstat"] = mainstat
        if secondarystat is not UNSET:
            field_dict["secondarystat"] = secondarystat
        if color is not UNSET:
            field_dict["color"] = color
        if icon is not UNSET:
            field_dict["icon"] = icon
        if node_radius is not UNSET:
            field_dict["nodeRadius"] = node_radius

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        id = d.pop("id", UNSET)

        title = d.pop("title", UNSET)

        subtitle = d.pop("subtitle", UNSET)

        mainstat = d.pop("mainstat", UNSET)

        secondarystat = d.pop("secondarystat", UNSET)

        color = d.pop("color", UNSET)

        icon = d.pop("icon", UNSET)

        node_radius = d.pop("nodeRadius", UNSET)

        node = cls(
            id=id,
            title=title,
            subtitle=subtitle,
            mainstat=mainstat,
            secondarystat=secondarystat,
            color=color,
            icon=icon,
            node_radius=node_radius,
        )

        node.additional_properties = d
        return node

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
