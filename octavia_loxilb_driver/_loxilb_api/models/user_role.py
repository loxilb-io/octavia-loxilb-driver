from enum import Enum


class UserRole(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"

    def __str__(self) -> str:
        return str(self.value)
