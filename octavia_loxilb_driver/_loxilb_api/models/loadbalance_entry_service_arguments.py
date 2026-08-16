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

from ..models.loadbalance_entry_service_arguments_mode import (
    LoadbalanceEntryServiceArgumentsMode,
)
from ..models.loadbalance_entry_service_arguments_oper import (
    LoadbalanceEntryServiceArgumentsOper,
)
from ..models.loadbalance_entry_service_arguments_probetype import (
    LoadbalanceEntryServiceArgumentsProbetype,
)
from ..models.loadbalance_entry_service_arguments_protocol import (
    LoadbalanceEntryServiceArgumentsProtocol,
)
from ..models.loadbalance_entry_service_arguments_security import (
    LoadbalanceEntryServiceArgumentsSecurity,
)
from ..models.loadbalance_entry_service_arguments_sel import (
    LoadbalanceEntryServiceArgumentsSel,
)
from ..types import UNSET, Unset

T = TypeVar("T", bound="LoadbalanceEntryServiceArguments")


@_attrs_define
class LoadbalanceEntryServiceArguments:
    """
    Attributes:
        external_ip (str): IP address for external access
        port (int): (Min) port number for the access
        private_ip (Union[Unset, str]): private IP (NAT'd) address for external access
        port_max (Union[Unset, int]): Max port number(range) for the access
        protocol (Union[Unset, LoadbalanceEntryServiceArgumentsProtocol]): value for access protocol
        sel (Union[Unset, LoadbalanceEntryServiceArgumentsSel]): value for load balance algorithim(0-rr, 1-hash,
            2-priority, 3-persist, 4-lc, 5-n2, 6-n3, 0-default)
        bgp (Union[Unset, bool]): value for BGP enable or not
        monitor (Union[Unset, bool]): value for monitoring enabled or not
        probetype (Union[Unset, LoadbalanceEntryServiceArgumentsProbetype]): probe type for any end-point of this entry
        probeport (Union[Unset, int]): probe port if probetype is tcp/udp/sctp
        probereq (Union[Unset, str]): probe request string
        proberesp (Union[Unset, str]): probe response string
        managed (Union[Unset, bool]): externally managed rule or not
        mode (Union[Unset, LoadbalanceEntryServiceArgumentsMode]): value for NAT mode (0-DNAT,1-onearm, 2-fullnat,
            3-dsr, 4-fullproxy, 5-hostonearm, 0-default)
        security (Union[Unset, LoadbalanceEntryServiceArgumentsSecurity]): value for Security mode (0-Plain, 1-https,
            1-tls, 2-e2ehttps, 0-default)
        block (Union[Unset, int]): block-number if any of this LB entry
        inactive_time_out (Union[Unset, int]): value for inactivity timeout (in seconds)
        probe_timeout (Union[Unset, int]): value for probe timer (in seconds)
        probe_retries (Union[Unset, int]): value for probe retries
        name (Union[Unset, str]): service name
        snat (Union[Unset, bool]): snat rule
        oper (Union[Unset, LoadbalanceEntryServiceArgumentsOper]): end-point specific op (0-create, 1-attachEP,
            2-detachEP)
        host (Union[Unset, str]): Ingress specific host URL path
        proxyprotocolv2 (Union[Unset, bool]): flag to enable proxy protocol v2
        egress (Union[Unset, bool]): flag to indicate an egress rule
    """

    external_ip: str
    port: int
    private_ip: Union[Unset, str] = UNSET
    port_max: Union[Unset, int] = UNSET
    protocol: Union[Unset, LoadbalanceEntryServiceArgumentsProtocol] = UNSET
    sel: Union[Unset, LoadbalanceEntryServiceArgumentsSel] = UNSET
    bgp: Union[Unset, bool] = UNSET
    monitor: Union[Unset, bool] = UNSET
    probetype: Union[Unset, LoadbalanceEntryServiceArgumentsProbetype] = UNSET
    probeport: Union[Unset, int] = UNSET
    probereq: Union[Unset, str] = UNSET
    proberesp: Union[Unset, str] = UNSET
    managed: Union[Unset, bool] = UNSET
    mode: Union[Unset, LoadbalanceEntryServiceArgumentsMode] = UNSET
    security: Union[Unset, LoadbalanceEntryServiceArgumentsSecurity] = UNSET
    block: Union[Unset, int] = UNSET
    inactive_time_out: Union[Unset, int] = UNSET
    probe_timeout: Union[Unset, int] = UNSET
    probe_retries: Union[Unset, int] = UNSET
    name: Union[Unset, str] = UNSET
    snat: Union[Unset, bool] = UNSET
    oper: Union[Unset, LoadbalanceEntryServiceArgumentsOper] = UNSET
    host: Union[Unset, str] = UNSET
    proxyprotocolv2: Union[Unset, bool] = UNSET
    egress: Union[Unset, bool] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        external_ip = self.external_ip

        port = self.port

        private_ip = self.private_ip

        port_max = self.port_max

        protocol: Union[Unset, str] = UNSET
        if not isinstance(self.protocol, Unset):
            protocol = self.protocol.value

        sel: Union[Unset, int] = UNSET
        if not isinstance(self.sel, Unset):
            sel = self.sel.value

        bgp = self.bgp

        monitor = self.monitor

        probetype: Union[Unset, str] = UNSET
        if not isinstance(self.probetype, Unset):
            probetype = self.probetype.value

        probeport = self.probeport

        probereq = self.probereq

        proberesp = self.proberesp

        managed = self.managed

        mode: Union[Unset, int] = UNSET
        if not isinstance(self.mode, Unset):
            mode = self.mode.value

        security: Union[Unset, int] = UNSET
        if not isinstance(self.security, Unset):
            security = self.security.value

        block = self.block

        inactive_time_out = self.inactive_time_out

        probe_timeout = self.probe_timeout

        probe_retries = self.probe_retries

        name = self.name

        snat = self.snat

        oper: Union[Unset, int] = UNSET
        if not isinstance(self.oper, Unset):
            oper = self.oper.value

        host = self.host

        proxyprotocolv2 = self.proxyprotocolv2

        egress = self.egress

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "externalIP": external_ip,
                "port": port,
            }
        )
        if private_ip is not UNSET:
            field_dict["privateIP"] = private_ip
        if port_max is not UNSET:
            field_dict["portMax"] = port_max
        if protocol is not UNSET:
            field_dict["protocol"] = protocol
        if sel is not UNSET:
            field_dict["sel"] = sel
        if bgp is not UNSET:
            field_dict["bgp"] = bgp
        if monitor is not UNSET:
            field_dict["monitor"] = monitor
        if probetype is not UNSET:
            field_dict["probetype"] = probetype
        if probeport is not UNSET:
            field_dict["probeport"] = probeport
        if probereq is not UNSET:
            field_dict["probereq"] = probereq
        if proberesp is not UNSET:
            field_dict["proberesp"] = proberesp
        if managed is not UNSET:
            field_dict["managed"] = managed
        if mode is not UNSET:
            field_dict["mode"] = mode
        if security is not UNSET:
            field_dict["security"] = security
        if block is not UNSET:
            field_dict["block"] = block
        if inactive_time_out is not UNSET:
            field_dict["inactiveTimeOut"] = inactive_time_out
        if probe_timeout is not UNSET:
            field_dict["probeTimeout"] = probe_timeout
        if probe_retries is not UNSET:
            field_dict["probeRetries"] = probe_retries
        if name is not UNSET:
            field_dict["name"] = name
        if snat is not UNSET:
            field_dict["snat"] = snat
        if oper is not UNSET:
            field_dict["oper"] = oper
        if host is not UNSET:
            field_dict["host"] = host
        if proxyprotocolv2 is not UNSET:
            field_dict["proxyprotocolv2"] = proxyprotocolv2
        if egress is not UNSET:
            field_dict["egress"] = egress

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        external_ip = d.pop("externalIP")

        port = d.pop("port")

        private_ip = d.pop("privateIP", UNSET)

        port_max = d.pop("portMax", UNSET)

        _protocol = d.pop("protocol", UNSET)
        protocol: Union[Unset, LoadbalanceEntryServiceArgumentsProtocol]
        if isinstance(_protocol, Unset):
            protocol = UNSET
        else:
            protocol = LoadbalanceEntryServiceArgumentsProtocol(_protocol)

        _sel = d.pop("sel", UNSET)
        sel: Union[Unset, LoadbalanceEntryServiceArgumentsSel]
        if isinstance(_sel, Unset):
            sel = UNSET
        else:
            sel = LoadbalanceEntryServiceArgumentsSel(_sel)

        bgp = d.pop("bgp", UNSET)

        monitor = d.pop("monitor", UNSET)

        _probetype = d.pop("probetype", UNSET)
        probetype: Union[Unset, LoadbalanceEntryServiceArgumentsProbetype]
        if isinstance(_probetype, Unset):
            probetype = UNSET
        else:
            probetype = LoadbalanceEntryServiceArgumentsProbetype(_probetype)

        probeport = d.pop("probeport", UNSET)

        probereq = d.pop("probereq", UNSET)

        proberesp = d.pop("proberesp", UNSET)

        managed = d.pop("managed", UNSET)

        _mode = d.pop("mode", UNSET)
        mode: Union[Unset, LoadbalanceEntryServiceArgumentsMode]
        if isinstance(_mode, Unset):
            mode = UNSET
        else:
            mode = LoadbalanceEntryServiceArgumentsMode(_mode)

        _security = d.pop("security", UNSET)
        security: Union[Unset, LoadbalanceEntryServiceArgumentsSecurity]
        if isinstance(_security, Unset):
            security = UNSET
        else:
            security = LoadbalanceEntryServiceArgumentsSecurity(_security)

        block = d.pop("block", UNSET)

        inactive_time_out = d.pop("inactiveTimeOut", UNSET)

        probe_timeout = d.pop("probeTimeout", UNSET)

        probe_retries = d.pop("probeRetries", UNSET)

        name = d.pop("name", UNSET)

        snat = d.pop("snat", UNSET)

        _oper = d.pop("oper", UNSET)
        oper: Union[Unset, LoadbalanceEntryServiceArgumentsOper]
        if isinstance(_oper, Unset):
            oper = UNSET
        else:
            oper = LoadbalanceEntryServiceArgumentsOper(_oper)

        host = d.pop("host", UNSET)

        proxyprotocolv2 = d.pop("proxyprotocolv2", UNSET)

        egress = d.pop("egress", UNSET)

        loadbalance_entry_service_arguments = cls(
            external_ip=external_ip,
            port=port,
            private_ip=private_ip,
            port_max=port_max,
            protocol=protocol,
            sel=sel,
            bgp=bgp,
            monitor=monitor,
            probetype=probetype,
            probeport=probeport,
            probereq=probereq,
            proberesp=proberesp,
            managed=managed,
            mode=mode,
            security=security,
            block=block,
            inactive_time_out=inactive_time_out,
            probe_timeout=probe_timeout,
            probe_retries=probe_retries,
            name=name,
            snat=snat,
            oper=oper,
            host=host,
            proxyprotocolv2=proxyprotocolv2,
            egress=egress,
        )

        loadbalance_entry_service_arguments.additional_properties = d
        return loadbalance_entry_service_arguments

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
