from enum import Enum

class ReportsDownloadV1IndicesCodeReportsGetFormat(str, Enum):
    CSV = "csv"
    ZIP = "zip"

    def __str__(self) -> str:
        return str(self.value)
