from enum import Enum


class EndPointProbeType(str, Enum):
    HTTP = "http"
    HTTPS = "https"
    NONE = "none"
    PING = "ping"
    SCTP = "sctp"
    TCP = "tcp"
    UDP = "udp"

    def __str__(self) -> str:
        return str(self.value)
