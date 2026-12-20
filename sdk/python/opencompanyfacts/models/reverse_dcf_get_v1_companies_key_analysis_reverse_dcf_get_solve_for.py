from enum import Enum

class ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor(str, Enum):
    BOTH = "both"
    GROWTH_START = "growth_start"
    MARGIN_TARGET = "margin_target"

    def __str__(self) -> str:
        return str(self.value)
