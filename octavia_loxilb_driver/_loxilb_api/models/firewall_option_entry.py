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

T = TypeVar("T", bound="FirewallOptionEntry")


@_attrs_define
class FirewallOptionEntry:
    """
    Attributes:
        drop (Union[Unset, bool]): Drop any matching rule
        trap (Union[Unset, bool]): Trap anything matching rule
        redirect (Union[Unset, bool]): Redirect any matching rule
        allow (Union[Unset, bool]): Allow any matching rule
        record (Union[Unset, bool]): Record or dump for matching rule
        redirect_port_name (Union[Unset, str]): Redirect any matching rule
        fw_mark (Union[Unset, int]): Set a fwmark for any matching rule
        do_snat (Union[Unset, bool]): Do SNAT on matching rule
        to_ip (Union[Unset, str]): Modify to given IP in CIDR notation
        to_port (Union[Unset, int]): Modify to given Port (Zero if port is not to be modified)
        on_default (Union[Unset, bool]): Trigger only on default cases
        counter (Union[Unset, str]): traffic counters
    """

    drop: Union[Unset, bool] = UNSET
    trap: Union[Unset, bool] = UNSET
    redirect: Union[Unset, bool] = UNSET
    allow: Union[Unset, bool] = UNSET
    record: Union[Unset, bool] = UNSET
    redirect_port_name: Union[Unset, str] = UNSET
    fw_mark: Union[Unset, int] = UNSET
    do_snat: Union[Unset, bool] = UNSET
    to_ip: Union[Unset, str] = UNSET
    to_port: Union[Unset, int] = UNSET
    on_default: Union[Unset, bool] = UNSET
    counter: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        drop = self.drop

        trap = self.trap

        redirect = self.redirect

        allow = self.allow

        record = self.record

        redirect_port_name = self.redirect_port_name

        fw_mark = self.fw_mark

        do_snat = self.do_snat

        to_ip = self.to_ip

        to_port = self.to_port

        on_default = self.on_default

        counter = self.counter

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if drop is not UNSET:
            field_dict["drop"] = drop
        if trap is not UNSET:
            field_dict["trap"] = trap
        if redirect is not UNSET:
            field_dict["redirect"] = redirect
        if allow is not UNSET:
            field_dict["allow"] = allow
        if record is not UNSET:
            field_dict["record"] = record
        if redirect_port_name is not UNSET:
            field_dict["redirectPortName"] = redirect_port_name
        if fw_mark is not UNSET:
            field_dict["fwMark"] = fw_mark
        if do_snat is not UNSET:
            field_dict["doSnat"] = do_snat
        if to_ip is not UNSET:
            field_dict["toIP"] = to_ip
        if to_port is not UNSET:
            field_dict["toPort"] = to_port
        if on_default is not UNSET:
            field_dict["onDefault"] = on_default
        if counter is not UNSET:
            field_dict["counter"] = counter

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        drop = d.pop("drop", UNSET)

        trap = d.pop("trap", UNSET)

        redirect = d.pop("redirect", UNSET)

        allow = d.pop("allow", UNSET)

        record = d.pop("record", UNSET)

        redirect_port_name = d.pop("redirectPortName", UNSET)

        fw_mark = d.pop("fwMark", UNSET)

        do_snat = d.pop("doSnat", UNSET)

        to_ip = d.pop("toIP", UNSET)

        to_port = d.pop("toPort", UNSET)

        on_default = d.pop("onDefault", UNSET)

        counter = d.pop("counter", UNSET)

        firewall_option_entry = cls(
            drop=drop,
            trap=trap,
            redirect=redirect,
            allow=allow,
            record=record,
            redirect_port_name=redirect_port_name,
            fw_mark=fw_mark,
            do_snat=do_snat,
            to_ip=to_ip,
            to_port=to_port,
            on_default=on_default,
            counter=counter,
        )

        firewall_option_entry.additional_properties = d
        return firewall_option_entry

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
