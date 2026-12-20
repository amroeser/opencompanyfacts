from enum import Enum

class AiSettingsInProvider(str, Enum):
    ANTHROPIC = "anthropic"
    CLAUDE_CODE = "claude_code"
    LMSTUDIO = "lmstudio"
    OFF = "off"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"

    def __str__(self) -> str:
        return str(self.value)
