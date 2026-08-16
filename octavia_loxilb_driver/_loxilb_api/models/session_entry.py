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
    from ..models.session_entry_access_network_tunnel import (
        SessionEntryAccessNetworkTunnel,
    )
    from ..models.session_entry_core_network_tunnel import SessionEntryCoreNetworkTunnel


T = TypeVar("T", bound="SessionEntry")


@_attrs_define
class SessionEntry:
    """
    Attributes:
        ident (str): IP address and netmask
        session_ip (Union[Unset, str]): IP address for nexthop
        access_network_tunnel (Union[Unset, SessionEntryAccessNetworkTunnel]):
        core_network_tunnel (Union[Unset, SessionEntryCoreNetworkTunnel]):
    """

    ident: str
    session_ip: Union[Unset, str] = UNSET
    access_network_tunnel: Union[Unset, "SessionEntryAccessNetworkTunnel"] = UNSET
    core_network_tunnel: Union[Unset, "SessionEntryCoreNetworkTunnel"] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.session_entry_access_network_tunnel import (
            SessionEntryAccessNetworkTunnel,
        )
        from ..models.session_entry_core_network_tunnel import (
            SessionEntryCoreNetworkTunnel,
        )

        ident = self.ident

        session_ip = self.session_ip

        access_network_tunnel: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.access_network_tunnel, Unset):
            access_network_tunnel = self.access_network_tunnel.to_dict()

        core_network_tunnel: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.core_network_tunnel, Unset):
            core_network_tunnel = self.core_network_tunnel.to_dict()

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "ident": ident,
            }
        )
        if session_ip is not UNSET:
            field_dict["sessionIP"] = session_ip
        if access_network_tunnel is not UNSET:
            field_dict["accessNetworkTunnel"] = access_network_tunnel
        if core_network_tunnel is not UNSET:
            field_dict["coreNetworkTunnel"] = core_network_tunnel

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.session_entry_access_network_tunnel import (
            SessionEntryAccessNetworkTunnel,
        )
        from ..models.session_entry_core_network_tunnel import (
            SessionEntryCoreNetworkTunnel,
        )

        d = src_dict.copy()
        ident = d.pop("ident")

        session_ip = d.pop("sessionIP", UNSET)

        _access_network_tunnel = d.pop("accessNetworkTunnel", UNSET)
        access_network_tunnel: Union[Unset, SessionEntryAccessNetworkTunnel]
        if isinstance(_access_network_tunnel, Unset):
            access_network_tunnel = UNSET
        else:
            access_network_tunnel = SessionEntryAccessNetworkTunnel.from_dict(
                _access_network_tunnel
            )

        _core_network_tunnel = d.pop("coreNetworkTunnel", UNSET)
        core_network_tunnel: Union[Unset, SessionEntryCoreNetworkTunnel]
        if isinstance(_core_network_tunnel, Unset):
            core_network_tunnel = UNSET
        else:
            core_network_tunnel = SessionEntryCoreNetworkTunnel.from_dict(
                _core_network_tunnel
            )

        session_entry = cls(
            ident=ident,
            session_ip=session_ip,
            access_network_tunnel=access_network_tunnel,
            core_network_tunnel=core_network_tunnel,
        )

        session_entry.additional_properties = d
        return session_entry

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
