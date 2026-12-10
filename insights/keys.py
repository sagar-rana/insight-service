from datetime import datetime, timedelta, timezone
from enum import Enum


class Metric(str, Enum):
    CLICKS = "clicks"
    IMPRESSIONS = "impressions"
    CLICK_TO_BASKET = "clickToBasket"


def hour_bucket(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y%m%d%H")


# Every key starts with the tenant, so one retailer can never read another's data.
def unique_users_key(tenant_id: str, campaign_id: str, metric: Metric, ts: datetime) -> str:
    return f"hll:{tenant_id}:{campaign_id}:{metric.value}:{hour_bucket(ts)}"


def dedup_key(tenant_id: str, event_id: str) -> str:
    return f"dedup:{tenant_id}:{event_id}"


def last_click_key(tenant_id: str, user_id: str, product_id: str) -> str:
    return f"attr:{tenant_id}:{user_id}:{product_id}"


def hours_between(start: datetime, end: datetime) -> list[datetime]:
    """Every hour bucket that overlaps [start, end)."""
    cur = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = []
    while cur < end:
        hours.append(cur)
        cur += timedelta(hours=1)
    return hours