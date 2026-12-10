from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class EventType(str, Enum):
    IMPRESSION = "impression"
    CLICK = "click"
    PRODUCT_VIEW = "product_view"
    ADD_TO_CART = "add_to_cart"


class Event(BaseModel):
    tenant_id: str  # set by the collector from the API key, never taken from the client
    event_id: str = Field(min_length=8, max_length=64)
    event_type: EventType
    user_id: str = Field(min_length=1, max_length=128)
    ts: datetime  # event time on the device, not arrival time
    campaign_id: str | None = None
    product_id: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "Event":
        if self.event_type in (EventType.IMPRESSION, EventType.CLICK) and not self.campaign_id:
            raise ValueError(f"campaign_id is required for {self.event_type.value}")
        if self.event_type in (EventType.CLICK, EventType.ADD_TO_CART) and not self.product_id:
            raise ValueError(f"product_id is required for {self.event_type.value}")
        if self.ts.tzinfo is None:
            self.ts = self.ts.replace(tzinfo=timezone.utc)
        return self