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

from ..models.end_point_probe_type import EndPointProbeType
from ..types import UNSET, Unset

T = TypeVar("T", bound="EndPoint")


@_attrs_define
class EndPoint:
    """
    Attributes:
        host_name (str): Host name in CIDR
        name (Union[Unset, str]): Endpoint Identifier
        inactive_re_tries (Union[Unset, int]): Number of inactive retries
        probe_type (Union[Unset, EndPointProbeType]): Type of probe used
        probe_req (Union[Unset, str]): URI for http/https probes
        probe_resp (Union[Unset, str]): Response for http/https probes
        probe_duration (Union[Unset, int]): How frequently to probe in seconds
        probe_port (Union[Unset, int]): The l4port to probe on
    """

    host_name: str
    name: Union[Unset, str] = UNSET
    inactive_re_tries: Union[Unset, int] = UNSET
    probe_type: Union[Unset, EndPointProbeType] = UNSET
    probe_req: Union[Unset, str] = UNSET
    probe_resp: Union[Unset, str] = UNSET
    probe_duration: Union[Unset, int] = UNSET
    probe_port: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        host_name = self.host_name

        name = self.name

        inactive_re_tries = self.inactive_re_tries

        probe_type: Union[Unset, str] = UNSET
        if not isinstance(self.probe_type, Unset):
            probe_type = self.probe_type.value

        probe_req = self.probe_req

        probe_resp = self.probe_resp

        probe_duration = self.probe_duration

        probe_port = self.probe_port

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "hostName": host_name,
            }
        )
        if name is not UNSET:
            field_dict["name"] = name
        if inactive_re_tries is not UNSET:
            field_dict["inactiveReTries"] = inactive_re_tries
        if probe_type is not UNSET:
            field_dict["probeType"] = probe_type
        if probe_req is not UNSET:
            field_dict["probeReq"] = probe_req
        if probe_resp is not UNSET:
            field_dict["probeResp"] = probe_resp
        if probe_duration is not UNSET:
            field_dict["probeDuration"] = probe_duration
        if probe_port is not UNSET:
            field_dict["probePort"] = probe_port

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        host_name = d.pop("hostName")

        name = d.pop("name", UNSET)

        inactive_re_tries = d.pop("inactiveReTries", UNSET)

        _probe_type = d.pop("probeType", UNSET)
        probe_type: Union[Unset, EndPointProbeType]
        if isinstance(_probe_type, Unset):
            probe_type = UNSET
        else:
            probe_type = EndPointProbeType(_probe_type)

        probe_req = d.pop("probeReq", UNSET)

        probe_resp = d.pop("probeResp", UNSET)

        probe_duration = d.pop("probeDuration", UNSET)

        probe_port = d.pop("probePort", UNSET)

        end_point = cls(
            host_name=host_name,
            name=name,
            inactive_re_tries=inactive_re_tries,
            probe_type=probe_type,
            probe_req=probe_req,
            probe_resp=probe_resp,
            probe_duration=probe_duration,
            probe_port=probe_port,
        )

        end_point.additional_properties = d
        return end_point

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
