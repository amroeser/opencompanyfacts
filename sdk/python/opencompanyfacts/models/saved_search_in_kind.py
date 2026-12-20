from enum import Enum

class SavedSearchInKind(str, Enum):
    COMPANIES = "companies"
    FILINGS = "filings"
    PASSAGES = "passages"
    SCREENER = "screener"

    def __str__(self) -> str:
        return str(self.value)
