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

T = TypeVar("T", bound="Edge")


@_attrs_define
class Edge:
    """
    Attributes:
        id (Union[Unset, str]):
        source (Union[Unset, str]):
        target (Union[Unset, str]):
        mainstat (Union[Unset, float]):
        secondarystat (Union[Unset, float]):
        thickness (Union[Unset, int]):
        color (Union[Unset, str]):
    """

    id: Union[Unset, str] = UNSET
    source: Union[Unset, str] = UNSET
    target: Union[Unset, str] = UNSET
    mainstat: Union[Unset, float] = UNSET
    secondarystat: Union[Unset, float] = UNSET
    thickness: Union[Unset, int] = UNSET
    color: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        id = self.id

        source = self.source

        target = self.target

        mainstat = self.mainstat

        secondarystat = self.secondarystat

        thickness = self.thickness

        color = self.color

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if id is not UNSET:
            field_dict["id"] = id
        if source is not UNSET:
            field_dict["source"] = source
        if target is not UNSET:
            field_dict["target"] = target
        if mainstat is not UNSET:
            field_dict["mainstat"] = mainstat
        if secondarystat is not UNSET:
            field_dict["secondarystat"] = secondarystat
        if thickness is not UNSET:
            field_dict["thickness"] = thickness
        if color is not UNSET:
            field_dict["color"] = color

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        id = d.pop("id", UNSET)

        source = d.pop("source", UNSET)

        target = d.pop("target", UNSET)

        mainstat = d.pop("mainstat", UNSET)

        secondarystat = d.pop("secondarystat", UNSET)

        thickness = d.pop("thickness", UNSET)

        color = d.pop("color", UNSET)

        edge = cls(
            id=id,
            source=source,
            target=target,
            mainstat=mainstat,
            secondarystat=secondarystat,
            thickness=thickness,
            color=color,
        )

        edge.additional_properties = d
        return edge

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
