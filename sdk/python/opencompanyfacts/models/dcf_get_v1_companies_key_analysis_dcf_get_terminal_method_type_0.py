from enum import Enum

class DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0(str, Enum):
    GORDON = "gordon"
    MULTIPLE = "multiple"

    def __str__(self) -> str:
        return str(self.value)
