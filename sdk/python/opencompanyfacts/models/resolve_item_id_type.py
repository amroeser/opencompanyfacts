from enum import Enum

class ResolveItemIdType(str, Enum):
    AUTO = "auto"
    CIK = "cik"
    FIGI = "figi"
    ISIN = "isin"
    LEI = "lei"
    NAME = "name"
    TICKER = "ticker"

    def __str__(self) -> str:
        return str(self.value)
