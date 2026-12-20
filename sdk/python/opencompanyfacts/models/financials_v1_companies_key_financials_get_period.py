from enum import Enum

class FinancialsV1CompaniesKeyFinancialsGetPeriod(str, Enum):
    ALL = "all"
    ANNUAL = "annual"
    INTERIM = "interim"

    def __str__(self) -> str:
        return str(self.value)
