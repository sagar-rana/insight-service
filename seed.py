"""Push a few sample events through EventProcessor into Redis, so the API has data without Kafka.

Event ids are fixed, so a second run shows every event as a duplicate.
"""

from datetime import datetime, timezone

from redis import Redis

from insights.config import Settings
from insights.events import Event
from insights.processor import EventProcessor


def sample_events(ts: datetime, tenant: str = "flipkart") -> list[Event]:
    def ev(event_id, event_type, user, **kw):
        return Event(tenant_id=tenant, event_id=event_id, event_type=event_type, user_id=user, ts=ts, **kw)

    return [
        ev("seed-imp-u1", "impression", "u1", campaign_id="C7"),
        ev("seed-imp-u2", "impression", "u2", campaign_id="C7"),
        ev("seed-imp-u3", "impression", "u3", campaign_id="C7"),
        ev("seed-clk-u1", "click", "u1", campaign_id="C7", product_id="P1"),
        ev("seed-clk-u1", "click", "u1", campaign_id="C7", product_id="P1"),  # SDK retry, same event_id
        ev("seed-clk-u2", "click", "u2", campaign_id="C7", product_id="P2"),
        ev("seed-cart-u1", "add_to_cart", "u1", product_id="P1"),  # clicked P1 before -> attributed
        ev("seed-cart-u3", "add_to_cart", "u3", product_id="P1"),  # never clicked -> not attributed
    ]


if __name__ == "__main__":
    settings = Settings()
    processor = EventProcessor(Redis.from_url(settings.redis_url), settings)
    for event in sample_events(datetime.now(timezone.utc)):
        outcome = processor.handle(event)
        print(f"{event.event_type.value:<12} {event.user_id}  {event.event_id:<13} -> {outcome.value}")
    print("\nexpected for C7: impressions=3, clicks=2, clickToBasket=1")
