import json
from io import BytesIO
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

from ..types import UNSET, File, FileJsonType, Unset

T = TypeVar("T", bound="PostConfigImportBody")


@_attrs_define
class PostConfigImportBody:
    """
    Attributes:
        configuration (Union[Unset, File]): The configuration file to upload.
    """

    configuration: Union[Unset, File] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        configuration: Union[Unset, FileJsonType] = UNSET
        if not isinstance(self.configuration, Unset):
            configuration = self.configuration.to_tuple()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if configuration is not UNSET:
            field_dict["configuration"] = configuration

        return field_dict

    def to_multipart(self) -> Dict[str, Any]:
        configuration: Union[Unset, FileJsonType] = UNSET
        if not isinstance(self.configuration, Unset):
            configuration = self.configuration.to_tuple()

        field_dict: Dict[str, Any] = {}
        for prop_name, prop in self.additional_properties.items():
            field_dict[prop_name] = (None, str(prop).encode(), "text/plain")

        field_dict.update({})
        if configuration is not UNSET:
            field_dict["configuration"] = configuration

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        _configuration = d.pop("configuration", UNSET)
        configuration: Union[Unset, File]
        if isinstance(_configuration, Unset):
            configuration = UNSET
        else:
            configuration = File(payload=BytesIO(_configuration))

        post_config_import_body = cls(
            configuration=configuration,
        )

        post_config_import_body.additional_properties = d
        return post_config_import_body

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
