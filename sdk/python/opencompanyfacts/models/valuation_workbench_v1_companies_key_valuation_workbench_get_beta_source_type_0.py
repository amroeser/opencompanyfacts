from enum import Enum

class ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0(str, Enum):
    DAMODARAN = "damodaran"
    OWN = "own"
    PEERS = "peers"

    def __str__(self) -> str:
        return str(self.value)
