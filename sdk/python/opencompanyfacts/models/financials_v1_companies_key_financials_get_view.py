from enum import Enum

class FinancialsV1CompaniesKeyFinancialsGetView(str, Enum):
    AS_REPORTED = "as_reported"
    STANDARDIZED = "standardized"

    def __str__(self) -> str:
        return str(self.value)
