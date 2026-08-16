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
    from ..models.edge import Edge
    from ..models.node import Node
    from ..models.node_graph_shcmea_meta import NodeGraphShcmeaMeta


T = TypeVar("T", bound="NodeGraphShcmea")


@_attrs_define
class NodeGraphShcmea:
    """
    Attributes:
        schema_version (Union[Unset, int]):
        meta (Union[Unset, NodeGraphShcmeaMeta]):
        nodes (Union[Unset, List['Node']]):
        edges (Union[Unset, List['Edge']]):
    """

    schema_version: Union[Unset, int] = UNSET
    meta: Union[Unset, "NodeGraphShcmeaMeta"] = UNSET
    nodes: Union[Unset, List["Node"]] = UNSET
    edges: Union[Unset, List["Edge"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.edge import Edge
        from ..models.node import Node
        from ..models.node_graph_shcmea_meta import NodeGraphShcmeaMeta

        schema_version = self.schema_version

        meta: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.meta, Unset):
            meta = self.meta.to_dict()

        nodes: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.nodes, Unset):
            nodes = []
            for nodes_item_data in self.nodes:
                nodes_item = nodes_item_data.to_dict()
                nodes.append(nodes_item)

        edges: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.edges, Unset):
            edges = []
            for edges_item_data in self.edges:
                edges_item = edges_item_data.to_dict()
                edges.append(edges_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if schema_version is not UNSET:
            field_dict["schemaVersion"] = schema_version
        if meta is not UNSET:
            field_dict["meta"] = meta
        if nodes is not UNSET:
            field_dict["nodes"] = nodes
        if edges is not UNSET:
            field_dict["edges"] = edges

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.edge import Edge
        from ..models.node import Node
        from ..models.node_graph_shcmea_meta import NodeGraphShcmeaMeta

        d = src_dict.copy()
        schema_version = d.pop("schemaVersion", UNSET)

        _meta = d.pop("meta", UNSET)
        meta: Union[Unset, NodeGraphShcmeaMeta]
        if isinstance(_meta, Unset):
            meta = UNSET
        else:
            meta = NodeGraphShcmeaMeta.from_dict(_meta)

        nodes = []
        _nodes = d.pop("nodes", UNSET)
        for nodes_item_data in _nodes or []:
            nodes_item = Node.from_dict(nodes_item_data)

            nodes.append(nodes_item)

        edges = []
        _edges = d.pop("edges", UNSET)
        for edges_item_data in _edges or []:
            edges_item = Edge.from_dict(edges_item_data)

            edges.append(edges_item)

        node_graph_shcmea = cls(
            schema_version=schema_version,
            meta=meta,
            nodes=nodes,
            edges=edges,
        )

        node_graph_shcmea.additional_properties = d
        return node_graph_shcmea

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
