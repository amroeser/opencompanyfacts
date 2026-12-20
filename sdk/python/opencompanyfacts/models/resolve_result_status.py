from enum import Enum

class ResolveResultStatus(str, Enum):
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    MATCHED = "matched"
    NOT_FOUND = "not_found"

    def __str__(self) -> str:
        return str(self.value)
