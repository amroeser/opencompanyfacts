from enum import Enum

class WebhookPatchEventsType0Item(str, Enum):
    DATA_HEALTH_ALARM = "data.health.alarm"
    FILING_PROCESSED = "filing.processed"
    NEWS_COMPANY_SPIKE = "news.company.spike"
    NEWS_STORY_IMPORTANT = "news.story.important"
    PRICE_MOVE_EXPLAINED = "price_move.explained"
    PRICE_MOVE_SILENT_DIVERGENCE = "price_move.silent_divergence"

    def __str__(self) -> str:
        return str(self.value)
