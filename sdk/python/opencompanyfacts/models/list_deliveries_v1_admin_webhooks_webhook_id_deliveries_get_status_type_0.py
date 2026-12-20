from enum import Enum

class ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0(str, Enum):
    DEAD = "dead"
    DELIVERED = "delivered"
    PENDING = "pending"

    def __str__(self) -> str:
        return str(self.value)
