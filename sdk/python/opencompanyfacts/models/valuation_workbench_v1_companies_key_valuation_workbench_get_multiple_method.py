from enum import Enum

class ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod(str, Enum):
    IQR = "iqr"
    MEAN = "mean"
    MEDIAN = "median"
    TRIMMED = "trimmed"

    def __str__(self) -> str:
        return str(self.value)
