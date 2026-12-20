from enum import Enum

class DcfOverridesTerminalMethodType0(str, Enum):
    GORDON = "gordon"
    MULTIPLE = "multiple"

    def __str__(self) -> str:
        return str(self.value)
