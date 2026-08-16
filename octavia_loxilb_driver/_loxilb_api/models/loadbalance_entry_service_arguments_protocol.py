from enum import Enum


class LoadbalanceEntryServiceArgumentsProtocol(str, Enum):
    ICMP = "icmp"
    SCTP = "sctp"
    TCP = "tcp"
    UDP = "udp"

    def __str__(self) -> str:
        return str(self.value)
