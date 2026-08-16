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

T = TypeVar("T", bound="LoadbalanceEntryEndpointsItem")


@_attrs_define
class LoadbalanceEntryEndpointsItem:
    """
    Attributes:
        endpoint_ip (str): IP address for external access
        weight (int): Weight for the load balancing
        target_port (int): port number for access service
        state (Union[Unset, str]): state of the endpoint
        counter (Union[Unset, str]): traffic counters of the endpoint
    """

    endpoint_ip: str
    weight: int
    target_port: int
    state: Union[Unset, str] = UNSET
    counter: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        endpoint_ip = self.endpoint_ip

        weight = self.weight

        target_port = self.target_port

        state = self.state

        counter = self.counter

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "endpointIP": endpoint_ip,
                "weight": weight,
                "targetPort": target_port,
            }
        )
        if state is not UNSET:
            field_dict["state"] = state
        if counter is not UNSET:
            field_dict["counter"] = counter

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        endpoint_ip = d.pop("endpointIP")

        weight = d.pop("weight")

        target_port = d.pop("targetPort")

        state = d.pop("state", UNSET)

        counter = d.pop("counter", UNSET)

        loadbalance_entry_endpoints_item = cls(
            endpoint_ip=endpoint_ip,
            weight=weight,
            target_port=target_port,
            state=state,
            counter=counter,
        )

        loadbalance_entry_endpoints_item.additional_properties = d
        return loadbalance_entry_endpoints_item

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
