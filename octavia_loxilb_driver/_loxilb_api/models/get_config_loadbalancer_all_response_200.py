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
    from ..models.loadbalance_entry import LoadbalanceEntry


T = TypeVar("T", bound="GetConfigLoadbalancerAllResponse200")


@_attrs_define
class GetConfigLoadbalancerAllResponse200:
    """
    Attributes:
        lb_attr (Union[Unset, List['LoadbalanceEntry']]):
    """

    lb_attr: Union[Unset, List["LoadbalanceEntry"]] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.loadbalance_entry import LoadbalanceEntry

        lb_attr: Union[Unset, List[Dict[str, Any]]] = UNSET
        if not isinstance(self.lb_attr, Unset):
            lb_attr = []
            for lb_attr_item_data in self.lb_attr:
                lb_attr_item = lb_attr_item_data.to_dict()
                lb_attr.append(lb_attr_item)

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if lb_attr is not UNSET:
            field_dict["lbAttr"] = lb_attr

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.loadbalance_entry import LoadbalanceEntry

        d = src_dict.copy()
        lb_attr = []
        _lb_attr = d.pop("lbAttr", UNSET)
        for lb_attr_item_data in _lb_attr or []:
            lb_attr_item = LoadbalanceEntry.from_dict(lb_attr_item_data)

            lb_attr.append(lb_attr_item)

        get_config_loadbalancer_all_response_200 = cls(
            lb_attr=lb_attr,
        )

        get_config_loadbalancer_all_response_200.additional_properties = d
        return get_config_loadbalancer_all_response_200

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
