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

T = TypeVar("T", bound="EndPointGetEntry")


@_attrs_define
class EndPointGetEntry:
    """
    Attributes:
        host_name (Union[Unset, str]): Host name
        name (Union[Unset, str]): Endpoint Identifier
        inactive_re_tries (Union[Unset, int]): Number of inactive retries
        probe_type (Union[Unset, str]): Type of probe used
        probe_req (Union[Unset, str]): URI for http/https probes
        probe_resp (Union[Unset, str]): Response for http/https probes
        probe_duration (Union[Unset, int]): How frequently to probe in seconds
        probe_port (Union[Unset, int]): The l4port to probe on
        min_delay (Union[Unset, str]): Minimum delay seen for endpoint
        avg_delay (Union[Unset, str]): Average delay seen for endpoint
        max_delay (Union[Unset, str]): Maximum delay seen for endpoint
        curr_state (Union[Unset, str]): Current state of this endpoint
    """

    host_name: Union[Unset, str] = UNSET
    name: Union[Unset, str] = UNSET
    inactive_re_tries: Union[Unset, int] = UNSET
    probe_type: Union[Unset, str] = UNSET
    probe_req: Union[Unset, str] = UNSET
    probe_resp: Union[Unset, str] = UNSET
    probe_duration: Union[Unset, int] = UNSET
    probe_port: Union[Unset, int] = UNSET
    min_delay: Union[Unset, str] = UNSET
    avg_delay: Union[Unset, str] = UNSET
    max_delay: Union[Unset, str] = UNSET
    curr_state: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        host_name = self.host_name

        name = self.name

        inactive_re_tries = self.inactive_re_tries

        probe_type = self.probe_type

        probe_req = self.probe_req

        probe_resp = self.probe_resp

        probe_duration = self.probe_duration

        probe_port = self.probe_port

        min_delay = self.min_delay

        avg_delay = self.avg_delay

        max_delay = self.max_delay

        curr_state = self.curr_state

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if host_name is not UNSET:
            field_dict["hostName"] = host_name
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
        if min_delay is not UNSET:
            field_dict["minDelay"] = min_delay
        if avg_delay is not UNSET:
            field_dict["avgDelay"] = avg_delay
        if max_delay is not UNSET:
            field_dict["maxDelay"] = max_delay
        if curr_state is not UNSET:
            field_dict["currState"] = curr_state

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        host_name = d.pop("hostName", UNSET)

        name = d.pop("name", UNSET)

        inactive_re_tries = d.pop("inactiveReTries", UNSET)

        probe_type = d.pop("probeType", UNSET)

        probe_req = d.pop("probeReq", UNSET)

        probe_resp = d.pop("probeResp", UNSET)

        probe_duration = d.pop("probeDuration", UNSET)

        probe_port = d.pop("probePort", UNSET)

        min_delay = d.pop("minDelay", UNSET)

        avg_delay = d.pop("avgDelay", UNSET)

        max_delay = d.pop("maxDelay", UNSET)

        curr_state = d.pop("currState", UNSET)

        end_point_get_entry = cls(
            host_name=host_name,
            name=name,
            inactive_re_tries=inactive_re_tries,
            probe_type=probe_type,
            probe_req=probe_req,
            probe_resp=probe_resp,
            probe_duration=probe_duration,
            probe_port=probe_port,
            min_delay=min_delay,
            avg_delay=avg_delay,
            max_delay=max_delay,
            curr_state=curr_state,
        )

        end_point_get_entry.additional_properties = d
        return end_point_get_entry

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
