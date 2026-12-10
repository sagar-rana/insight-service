import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from redis import Redis

from insights.config import TenantRegistry
from insights.keys import Metric, hour_bucket, hours_between, unique_users_key


class InsightsError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class TTLCache:
    """Small in-process cache. Production would use a shared Redis cache."""

    def __init__(self, ttl_seconds: float, max_items: int = 10_000):
        self.ttl = ttl_seconds
        self.max_items = max_items
        self._data: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if expires < time.monotonic():
            del self._data[key]
            return None
        return value

    def set(self, key: str, value: Any) -> None:
        if self.ttl <= 0:
            return
        if len(self._data) >= self.max_items:
            self._data.clear()
        self._data[key] = (time.monotonic() + self.ttl, value)


@dataclass
class InsightsService:
    redis: Redis
    tenants: TenantRegistry
    cache: TTLCache
    max_query_days: int = 90

    def unique_customers(
        self,
        tenant_id: str,
        campaign_id: str,
        metric: Metric,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> dict:
        now = datetime.now(timezone.utc)
        end = _utc(end) if end else now
        start = _utc(start) if start else end - timedelta(hours=24)
        if start >= end:
            raise InsightsError(400, "'from' must be before 'to'")
        if end - start > timedelta(days=self.max_query_days):
            raise InsightsError(400, f"range must be at most {self.max_query_days} days")

        if not self.tenants.owns_campaign(tenant_id, campaign_id):
            raise InsightsError(404, "campaign not found")

        # Counts only change per hour bucket, so cache on the buckets, not exact timestamps.
        hours = hours_between(start, end)
        cache_key = f"{tenant_id}:{campaign_id}:{metric.value}:{hour_bucket(hours[0])}:{hour_bucket(hours[-1])}"
        count = self.cache.get(cache_key)
        if count is None:
            count = self._count(tenant_id, campaign_id, metric, hours)
            self.cache.set(cache_key, count)

        return {
            "campaignId": campaign_id,
            "metric": metric.value,
            "uniqueCustomers": count,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "source": "redis",
            "approximate": True,  # HyperLogLog, about 0.8% error
            "isFinal": False,  # set by the nightly batch in production
            "asOf": now.isoformat(),
        }

    def _count(self, tenant_id: str, campaign_id: str, metric: Metric, hours: list[datetime]) -> int:
        keys = [unique_users_key(tenant_id, campaign_id, metric, h) for h in hours]
        # PFCOUNT over many keys counts their union: a shopper seen in several hours counts once.
        return self.redis.pfcount(*keys)


def _utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)