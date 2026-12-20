from enum import Enum

class CredentialInProvider(str, Enum):
    ANTHROPIC = "anthropic"
    CLAUDE_CODE = "claude_code"
    LMSTUDIO = "lmstudio"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"

    def __str__(self) -> str:
        return str(self.value)
