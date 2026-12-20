from enum import Enum

class ReverseDcfBodySolveFor(str, Enum):
    BOTH = "both"
    GROWTH_START = "growth_start"
    MARGIN_TARGET = "margin_target"

    def __str__(self) -> str:
        return str(self.value)
