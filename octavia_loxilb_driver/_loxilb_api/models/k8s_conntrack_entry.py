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

T = TypeVar("T", bound="K8SConntrackEntry")


@_attrs_define
class K8SConntrackEntry:
    """
    Attributes:
        destination_pod (Union[Unset, str]): Pod name of the destination
        source_pod (Union[Unset, str]): Pod name of the soruce
        destination_namespace (Union[Unset, str]): Namespace of the destination
        source_namespace (Union[Unset, str]): Namespace of the source
        destination_node (Union[Unset, str]): Node of the destination
        source_node (Union[Unset, str]): Node of the source
        k_8_sserv_name (Union[Unset, str]): K8s service name
        destination_ip (Union[Unset, str]): IP address for externel access
        source_ip (Union[Unset, str]): IP address for externel access
        destination_port (Union[Unset, int]): port number for the access
        source_port (Union[Unset, int]): port number for the access
        protocol (Union[Unset, str]): value for access protocol
        conntrack_state (Union[Unset, str]): value for Conntrack state
        ident (Union[Unset, str]): value for Conntrack ident
        conntrack_act (Union[Unset, str]): value for Conntrack Act
        packets (Union[Unset, int]): Packet counts of the conntrack
        bytes_ (Union[Unset, int]): Packet bytes of the conntrack
        serv_name (Union[Unset, str]): Connection's Service Name
    """

    destination_pod: Union[Unset, str] = UNSET
    source_pod: Union[Unset, str] = UNSET
    destination_namespace: Union[Unset, str] = UNSET
    source_namespace: Union[Unset, str] = UNSET
    destination_node: Union[Unset, str] = UNSET
    source_node: Union[Unset, str] = UNSET
    k_8_sserv_name: Union[Unset, str] = UNSET
    destination_ip: Union[Unset, str] = UNSET
    source_ip: Union[Unset, str] = UNSET
    destination_port: Union[Unset, int] = UNSET
    source_port: Union[Unset, int] = UNSET
    protocol: Union[Unset, str] = UNSET
    conntrack_state: Union[Unset, str] = UNSET
    ident: Union[Unset, str] = UNSET
    conntrack_act: Union[Unset, str] = UNSET
    packets: Union[Unset, int] = UNSET
    bytes_: Union[Unset, int] = UNSET
    serv_name: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        destination_pod = self.destination_pod

        source_pod = self.source_pod

        destination_namespace = self.destination_namespace

        source_namespace = self.source_namespace

        destination_node = self.destination_node

        source_node = self.source_node

        k_8_sserv_name = self.k_8_sserv_name

        destination_ip = self.destination_ip

        source_ip = self.source_ip

        destination_port = self.destination_port

        source_port = self.source_port

        protocol = self.protocol

        conntrack_state = self.conntrack_state

        ident = self.ident

        conntrack_act = self.conntrack_act

        packets = self.packets

        bytes_ = self.bytes_

        serv_name = self.serv_name

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if destination_pod is not UNSET:
            field_dict["destinationPod"] = destination_pod
        if source_pod is not UNSET:
            field_dict["sourcePod"] = source_pod
        if destination_namespace is not UNSET:
            field_dict["destinationNamespace"] = destination_namespace
        if source_namespace is not UNSET:
            field_dict["sourceNamespace"] = source_namespace
        if destination_node is not UNSET:
            field_dict["destinationNode"] = destination_node
        if source_node is not UNSET:
            field_dict["sourceNode"] = source_node
        if k_8_sserv_name is not UNSET:
            field_dict["k8sservName"] = k_8_sserv_name
        if destination_ip is not UNSET:
            field_dict["destinationIP"] = destination_ip
        if source_ip is not UNSET:
            field_dict["sourceIP"] = source_ip
        if destination_port is not UNSET:
            field_dict["destinationPort"] = destination_port
        if source_port is not UNSET:
            field_dict["sourcePort"] = source_port
        if protocol is not UNSET:
            field_dict["protocol"] = protocol
        if conntrack_state is not UNSET:
            field_dict["conntrackState"] = conntrack_state
        if ident is not UNSET:
            field_dict["ident"] = ident
        if conntrack_act is not UNSET:
            field_dict["conntrackAct"] = conntrack_act
        if packets is not UNSET:
            field_dict["packets"] = packets
        if bytes_ is not UNSET:
            field_dict["bytes"] = bytes_
        if serv_name is not UNSET:
            field_dict["servName"] = serv_name

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        destination_pod = d.pop("destinationPod", UNSET)

        source_pod = d.pop("sourcePod", UNSET)

        destination_namespace = d.pop("destinationNamespace", UNSET)

        source_namespace = d.pop("sourceNamespace", UNSET)

        destination_node = d.pop("destinationNode", UNSET)

        source_node = d.pop("sourceNode", UNSET)

        k_8_sserv_name = d.pop("k8sservName", UNSET)

        destination_ip = d.pop("destinationIP", UNSET)

        source_ip = d.pop("sourceIP", UNSET)

        destination_port = d.pop("destinationPort", UNSET)

        source_port = d.pop("sourcePort", UNSET)

        protocol = d.pop("protocol", UNSET)

        conntrack_state = d.pop("conntrackState", UNSET)

        ident = d.pop("ident", UNSET)

        conntrack_act = d.pop("conntrackAct", UNSET)

        packets = d.pop("packets", UNSET)

        bytes_ = d.pop("bytes", UNSET)

        serv_name = d.pop("servName", UNSET)

        k8s_conntrack_entry = cls(
            destination_pod=destination_pod,
            source_pod=source_pod,
            destination_namespace=destination_namespace,
            source_namespace=source_namespace,
            destination_node=destination_node,
            source_node=source_node,
            k_8_sserv_name=k_8_sserv_name,
            destination_ip=destination_ip,
            source_ip=source_ip,
            destination_port=destination_port,
            source_port=source_port,
            protocol=protocol,
            conntrack_state=conntrack_state,
            ident=ident,
            conntrack_act=conntrack_act,
            packets=packets,
            bytes_=bytes_,
            serv_name=serv_name,
        )

        k8s_conntrack_entry.additional_properties = d
        return k8s_conntrack_entry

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
