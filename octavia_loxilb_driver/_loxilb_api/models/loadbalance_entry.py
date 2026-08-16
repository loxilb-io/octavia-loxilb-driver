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
    from ..models.loadbalance_entry_allowed_sources_item import (
        LoadbalanceEntryAllowedSourcesItem,
    )
    from ..models.loadbalance_entry_endpoints_item import LoadbalanceEntryEndpointsItem
    from ..models.loadbalance_entry_secondary_i_ps_item import (
        LoadbalanceEntrySecondaryIPsItem,
    )
    from ..models.loadbalance_entry_service_arguments import (
        LoadbalanceEntryServiceArguments,
    )


T = TypeVar("T", bound="LoadbalanceEntry")


@_attrs_define
class LoadbalanceEntry:
    """
    Attributes:
        service_arguments (LoadbalanceEntryServiceArguments):
        endpoints (List['LoadbalanceEntryEndpointsItem']): values of End point servers
        secondary_i_ps (Union[Unset, List['LoadbalanceEntrySecondaryIPsItem']]): values of Secondary IPs
        allowed_sources (Union[Unset, List['LoadbalanceEntryAllowedSourcesItem']]): values of allowed source IP
    """

    service_arguments: "LoadbalanceEntryServiceArguments"
    endpoints: List["LoadbalanceEntryEndpointsItem"]
    secondary_i_ps: Union[Unset, List["LoadbalanceEntrySecondaryIPsItem"]] = UNSET
    allowed_sources: Union[Unset, List["LoadbalanceEntryAllowedSourcesItem"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.loadbalance_entry_allowed_sources_item import (
            LoadbalanceEntryAllowedSourcesItem,
        )
        from ..models.loadbalance_entry_endpoints_item import (
            LoadbalanceEntryEndpointsItem,
        )
        from ..models.loadbalance_entry_secondary_i_ps_item import (
            LoadbalanceEntrySecondaryIPsItem,
        )
        from ..models.loadbalance_entry_service_arguments import (
            LoadbalanceEntryServiceArguments,
        )

        service_arguments = self.service_arguments.to_dict()

        endpoints = []
        for endpoints_item_data in self.endpoints:
            endpoints_item = endpoints_item_data.to_dict()
            endpoints.append(endpoints_item)

        secondary_i_ps: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.secondary_i_ps, Unset):
            secondary_i_ps = []
            for secondary_i_ps_item_data in self.secondary_i_ps:
                secondary_i_ps_item = secondary_i_ps_item_data.to_dict()
                secondary_i_ps.append(secondary_i_ps_item)

        allowed_sources: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.allowed_sources, Unset):
            allowed_sources = []
            for allowed_sources_item_data in self.allowed_sources:
                allowed_sources_item = allowed_sources_item_data.to_dict()
                allowed_sources.append(allowed_sources_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "serviceArguments": service_arguments,
                "endpoints": endpoints,
            }
        )
        if secondary_i_ps is not UNSET:
            field_dict["secondaryIPs"] = secondary_i_ps
        if allowed_sources is not UNSET:
            field_dict["allowedSources"] = allowed_sources

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.loadbalance_entry_allowed_sources_item import (
            LoadbalanceEntryAllowedSourcesItem,
        )
        from ..models.loadbalance_entry_endpoints_item import (
            LoadbalanceEntryEndpointsItem,
        )
        from ..models.loadbalance_entry_secondary_i_ps_item import (
            LoadbalanceEntrySecondaryIPsItem,
        )
        from ..models.loadbalance_entry_service_arguments import (
            LoadbalanceEntryServiceArguments,
        )

        d = src_dict.copy()
        service_arguments = LoadbalanceEntryServiceArguments.from_dict(
            d.pop("serviceArguments")
        )

        endpoints = []
        _endpoints = d.pop("endpoints")
        for endpoints_item_data in _endpoints:
            endpoints_item = LoadbalanceEntryEndpointsItem.from_dict(
                endpoints_item_data
            )

            endpoints.append(endpoints_item)

        secondary_i_ps = []
        _secondary_i_ps = d.pop("secondaryIPs", UNSET)
        for secondary_i_ps_item_data in _secondary_i_ps or []:
            secondary_i_ps_item = LoadbalanceEntrySecondaryIPsItem.from_dict(
                secondary_i_ps_item_data
            )

            secondary_i_ps.append(secondary_i_ps_item)

        allowed_sources = []
        _allowed_sources = d.pop("allowedSources", UNSET)
        for allowed_sources_item_data in _allowed_sources or []:
            allowed_sources_item = LoadbalanceEntryAllowedSourcesItem.from_dict(
                allowed_sources_item_data
            )

            allowed_sources.append(allowed_sources_item)

        loadbalance_entry = cls(
            service_arguments=service_arguments,
            endpoints=endpoints,
            secondary_i_ps=secondary_i_ps,
            allowed_sources=allowed_sources,
        )

        loadbalance_entry.additional_properties = d
        return loadbalance_entry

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
