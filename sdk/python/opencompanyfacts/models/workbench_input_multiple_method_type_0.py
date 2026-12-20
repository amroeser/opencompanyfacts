from enum import Enum

class WorkbenchInputMultipleMethodType0(str, Enum):
    IQR = "iqr"
    MEAN = "mean"
    MEDIAN = "median"
    TRIMMED = "trimmed"

    def __str__(self) -> str:
        return str(self.value)
