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
    from ..models.port_entry_port_hardware_information import (
        PortEntryPortHardwareInformation,
    )
    from ..models.port_entry_port_l2_information import PortEntryPortL2Information
    from ..models.port_entry_port_l3_information import PortEntryPortL3Information
    from ..models.port_entry_port_software_information import (
        PortEntryPortSoftwareInformation,
    )
    from ..models.port_entry_port_statistic_information import (
        PortEntryPortStatisticInformation,
    )


T = TypeVar("T", bound="PortEntry")


@_attrs_define
class PortEntry:
    """
    Attributes:
        port_name (Union[Unset, str]): The name of the Port interface
        port_no (Union[Unset, int]): Index of the Port
        zone (Union[Unset, str]): network zone
        port_software_information (Union[Unset, PortEntryPortSoftwareInformation]):
        port_hardware_information (Union[Unset, PortEntryPortHardwareInformation]):
        port_statistic_information (Union[Unset, PortEntryPortStatisticInformation]):
        port_l3_information (Union[Unset, PortEntryPortL3Information]):
        port_l2_information (Union[Unset, PortEntryPortL2Information]):
        dataplane_sync (Union[Unset, int]): Dataplan Sync check
    """

    port_name: Union[Unset, str] = UNSET
    port_no: Union[Unset, int] = UNSET
    zone: Union[Unset, str] = UNSET
    port_software_information: Union[Unset, "PortEntryPortSoftwareInformation"] = UNSET
    port_hardware_information: Union[Unset, "PortEntryPortHardwareInformation"] = UNSET
    port_statistic_information: Union[Unset, "PortEntryPortStatisticInformation"] = (
        UNSET
    )
    port_l3_information: Union[Unset, "PortEntryPortL3Information"] = UNSET
    port_l2_information: Union[Unset, "PortEntryPortL2Information"] = UNSET
    dataplane_sync: Union[Unset, int] = UNSET
    additional_properties: Dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        from ..models.port_entry_port_hardware_information import (
            PortEntryPortHardwareInformation,
        )
        from ..models.port_entry_port_l2_information import PortEntryPortL2Information
        from ..models.port_entry_port_l3_information import PortEntryPortL3Information
        from ..models.port_entry_port_software_information import (
            PortEntryPortSoftwareInformation,
        )
        from ..models.port_entry_port_statistic_information import (
            PortEntryPortStatisticInformation,
        )

        port_name = self.port_name

        port_no = self.port_no

        zone = self.zone

        port_software_information: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.port_software_information, Unset):
            port_software_information = self.port_software_information.to_dict()

        port_hardware_information: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.port_hardware_information, Unset):
            port_hardware_information = self.port_hardware_information.to_dict()

        port_statistic_information: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.port_statistic_information, Unset):
            port_statistic_information = self.port_statistic_information.to_dict()

        port_l3_information: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.port_l3_information, Unset):
            port_l3_information = self.port_l3_information.to_dict()

        port_l2_information: Union[Unset, Dict[str, Any]] = UNSET
        if not isinstance(self.port_l2_information, Unset):
            port_l2_information = self.port_l2_information.to_dict()

        dataplane_sync = self.dataplane_sync

        field_dict: Dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if port_name is not UNSET:
            field_dict["portName"] = port_name
        if port_no is not UNSET:
            field_dict["portNo"] = port_no
        if zone is not UNSET:
            field_dict["zone"] = zone
        if port_software_information is not UNSET:
            field_dict["portSoftwareInformation"] = port_software_information
        if port_hardware_information is not UNSET:
            field_dict["portHardwareInformation"] = port_hardware_information
        if port_statistic_information is not UNSET:
            field_dict["portStatisticInformation"] = port_statistic_information
        if port_l3_information is not UNSET:
            field_dict["portL3Information"] = port_l3_information
        if port_l2_information is not UNSET:
            field_dict["portL2Information"] = port_l2_information
        if dataplane_sync is not UNSET:
            field_dict["DataplaneSync"] = dataplane_sync

        return field_dict

    @classmethod
    def from_dict(cls: Type[T], src_dict: Dict[str, Any]) -> T:
        from ..models.port_entry_port_hardware_information import (
            PortEntryPortHardwareInformation,
        )
        from ..models.port_entry_port_l2_information import PortEntryPortL2Information
        from ..models.port_entry_port_l3_information import PortEntryPortL3Information
        from ..models.port_entry_port_software_information import (
            PortEntryPortSoftwareInformation,
        )
        from ..models.port_entry_port_statistic_information import (
            PortEntryPortStatisticInformation,
        )

        d = src_dict.copy()
        port_name = d.pop("portName", UNSET)

        port_no = d.pop("portNo", UNSET)

        zone = d.pop("zone", UNSET)

        _port_software_information = d.pop("portSoftwareInformation", UNSET)
        port_software_information: Union[Unset, PortEntryPortSoftwareInformation]
        if isinstance(_port_software_information, Unset):
            port_software_information = UNSET
        else:
            port_software_information = PortEntryPortSoftwareInformation.from_dict(
                _port_software_information
            )

        _port_hardware_information = d.pop("portHardwareInformation", UNSET)
        port_hardware_information: Union[Unset, PortEntryPortHardwareInformation]
        if isinstance(_port_hardware_information, Unset):
            port_hardware_information = UNSET
        else:
            port_hardware_information = PortEntryPortHardwareInformation.from_dict(
                _port_hardware_information
            )

        _port_statistic_information = d.pop("portStatisticInformation", UNSET)
        port_statistic_information: Union[Unset, PortEntryPortStatisticInformation]
        if isinstance(_port_statistic_information, Unset):
            port_statistic_information = UNSET
        else:
            port_statistic_information = PortEntryPortStatisticInformation.from_dict(
                _port_statistic_information
            )

        _port_l3_information = d.pop("portL3Information", UNSET)
        port_l3_information: Union[Unset, PortEntryPortL3Information]
        if isinstance(_port_l3_information, Unset):
            port_l3_information = UNSET
        else:
            port_l3_information = PortEntryPortL3Information.from_dict(
                _port_l3_information
            )

        _port_l2_information = d.pop("portL2Information", UNSET)
        port_l2_information: Union[Unset, PortEntryPortL2Information]
        if isinstance(_port_l2_information, Unset):
            port_l2_information = UNSET
        else:
            port_l2_information = PortEntryPortL2Information.from_dict(
                _port_l2_information
            )

        dataplane_sync = d.pop("DataplaneSync", UNSET)

        port_entry = cls(
            port_name=port_name,
            port_no=port_no,
            zone=zone,
            port_software_information=port_software_information,
            port_hardware_information=port_hardware_information,
            port_statistic_information=port_statistic_information,
            port_l3_information=port_l3_information,
            port_l2_information=port_l2_information,
            dataplane_sync=dataplane_sync,
        )

        port_entry.additional_properties = d
        return port_entry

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
