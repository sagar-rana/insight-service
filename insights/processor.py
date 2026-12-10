"""Turns events into Redis state. No Kafka here: in production a Kafka/Flink consumer calls handle()."""

from dataclasses import dataclass
from enum import Enum

from redis import Redis

from insights.config import Settings
from insights.events import Event, EventType
from insights.keys import Metric, dedup_key, last_click_key, unique_users_key


class Outcome(str, Enum):
    COUNTED = "counted"
    DUPLICATE = "duplicate"
    ATTRIBUTED = "attributed"
    NOT_ATTRIBUTED = "not_attributed"
    IGNORED = "ignored"


@dataclass
class EventProcessor:
    redis: Redis
    settings: Settings

    def handle(self, event: Event) -> Outcome:
        seen = dedup_key(event.tenant_id, event.event_id)
        if self.redis.exists(seen):
            return Outcome.DUPLICATE

        outcome = self._apply(event)

        # Marker goes in after the writes. A crash in between means the replay applies
        # the event again, which is safe because PFADD and SET are idempotent.
        self.redis.set(seen, 1, ex=self.settings.dedup_ttl_seconds)
        return outcome

    def _apply(self, e: Event) -> Outcome:
        if e.event_type == EventType.IMPRESSION:
            self._count(e, e.campaign_id, Metric.IMPRESSIONS)
            return Outcome.COUNTED

        if e.event_type == EventType.CLICK:
            self._count(e, e.campaign_id, Metric.CLICKS)
            # last click wins, remembered for the attribution window
            self.redis.set(
                last_click_key(e.tenant_id, e.user_id, e.product_id),
                e.campaign_id,
                ex=self.settings.attribution_window_seconds,
            )
            return Outcome.COUNTED

        if e.event_type == EventType.ADD_TO_CART:
            campaign = self.redis.get(last_click_key(e.tenant_id, e.user_id, e.product_id))
            if campaign is None:
                return Outcome.NOT_ATTRIBUTED
            self._count(e, campaign.decode(), Metric.CLICK_TO_BASKET)
            return Outcome.ATTRIBUTED

        return Outcome.IGNORED

    def _count(self, e: Event, campaign_id: str, metric: Metric) -> None:
        # bucketed by event time, so late events land in the right hour
        key = unique_users_key(e.tenant_id, campaign_id, metric, e.ts)
        pipe = self.redis.pipeline(transaction=False)
        pipe.pfadd(key, e.user_id)
        pipe.expire(key, self.settings.counter_ttl_seconds)
        pipe.execute()
