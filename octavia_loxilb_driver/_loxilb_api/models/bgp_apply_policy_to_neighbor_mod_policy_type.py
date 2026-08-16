from enum import Enum


class BGPApplyPolicyToNeighborModPolicyType(str, Enum):
    EXPORT = "export"
    IMPORT = "import"

    def __str__(self) -> str:
        return str(self.value)
