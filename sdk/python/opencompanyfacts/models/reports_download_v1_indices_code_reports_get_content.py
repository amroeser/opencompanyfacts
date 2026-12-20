from enum import Enum

class ReportsDownloadV1IndicesCodeReportsGetContent(str, Enum):
    ALL = "all"
    FINANCIALS = "financials"
    MANIFEST = "manifest"
    MARKDOWN = "markdown"

    def __str__(self) -> str:
        return str(self.value)
