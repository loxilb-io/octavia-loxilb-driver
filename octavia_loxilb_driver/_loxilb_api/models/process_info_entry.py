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

T = TypeVar("T", bound="ProcessInfoEntry")


@_attrs_define
class ProcessInfoEntry:
    """
    Attributes:
        pid (Union[Unset, str]): process ID
        user (Union[Unset, str]): User name that start the process
        priority (Union[Unset, str]): process priority
        nice (Union[Unset, str]): process nice value
        virt_memory (Union[Unset, str]): virtual memory usage
        resident_size (Union[Unset, str]): Physical memory usage
        shared_memory (Union[Unset, str]): Shared memory usage
        status (Union[Unset, str]): process status
        cpu_usage (Union[Unset, str]): CPU usage of the process
        memory_usage (Union[Unset, str]): Memory usage of the process
        time (Union[Unset, str]): Executation time
        command (Union[Unset, str]): process command
    """

    pid: Union[Unset, str] = UNSET
    user: Union[Unset, str] = UNSET
    priority: Union[Unset, str] = UNSET
    nice: Union[Unset, str] = UNSET
    virt_memory: Union[Unset, str] = UNSET
    resident_size: Union[Unset, str] = UNSET
    shared_memory: Union[Unset, str] = UNSET
    status: Union[Unset, str] = UNSET
    cpu_usage: Union[Unset, str] = UNSET
    memory_usage: Union[Unset, str] = UNSET
    time: Union[Unset, str] = UNSET
    command: Union[Unset, str] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        pid = self.pid

        user = self.user

        priority = self.priority

        nice = self.nice

        virt_memory = self.virt_memory

        resident_size = self.resident_size

        shared_memory = self.shared_memory

        status = self.status

        cpu_usage = self.cpu_usage

        memory_usage = self.memory_usage

        time = self.time

        command = self.command

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if pid is not UNSET:
            field_dict["pid"] = pid
        if user is not UNSET:
            field_dict["user"] = user
        if priority is not UNSET:
            field_dict["priority"] = priority
        if nice is not UNSET:
            field_dict["nice"] = nice
        if virt_memory is not UNSET:
            field_dict["virtMemory"] = virt_memory
        if resident_size is not UNSET:
            field_dict["residentSize"] = resident_size
        if shared_memory is not UNSET:
            field_dict["sharedMemory"] = shared_memory
        if status is not UNSET:
            field_dict["status"] = status
        if cpu_usage is not UNSET:
            field_dict["CPUUsage"] = cpu_usage
        if memory_usage is not UNSET:
            field_dict["MemoryUsage"] = memory_usage
        if time is not UNSET:
            field_dict["time"] = time
        if command is not UNSET:
            field_dict["command"] = command

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        d = src_dict.copy()
        pid = d.pop("pid", UNSET)

        user = d.pop("user", UNSET)

        priority = d.pop("priority", UNSET)

        nice = d.pop("nice", UNSET)

        virt_memory = d.pop("virtMemory", UNSET)

        resident_size = d.pop("residentSize", UNSET)

        shared_memory = d.pop("sharedMemory", UNSET)

        status = d.pop("status", UNSET)

        cpu_usage = d.pop("CPUUsage", UNSET)

        memory_usage = d.pop("MemoryUsage", UNSET)

        time = d.pop("time", UNSET)

        command = d.pop("command", UNSET)

        process_info_entry = cls(
            pid=pid,
            user=user,
            priority=priority,
            nice=nice,
            virt_memory=virt_memory,
            resident_size=resident_size,
            shared_memory=shared_memory,
            status=status,
            cpu_usage=cpu_usage,
            memory_usage=memory_usage,
            time=time,
            command=command,
        )

        process_info_entry.additional_properties = d
        return process_info_entry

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
