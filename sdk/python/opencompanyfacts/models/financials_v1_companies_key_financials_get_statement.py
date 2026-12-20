from enum import Enum

class FinancialsV1CompaniesKeyFinancialsGetStatement(str, Enum):
    ALL = "all"
    BS = "BS"
    CF = "CF"
    CI = "CI"
    EQ = "EQ"
    IS = "IS"
    SUP = "SUP"

    def __str__(self) -> str:
        return str(self.value)
