from enum import Enum

class DecisionSupportV1CompaniesKeyDecisionSupportGetProfile(str, Enum):
    AVERSE = "averse"
    NEUTRAL = "neutral"
    SEEKING = "seeking"

    def __str__(self) -> str:
        return str(self.value)
