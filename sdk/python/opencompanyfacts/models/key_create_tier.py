from enum import Enum

class KeyCreateTier(str, Enum):
    ENTERPRISE = "enterprise"
    INTERNAL = "internal"
    RESEARCH = "research"
    STANDARD = "standard"

    def __str__(self) -> str:
        return str(self.value)
