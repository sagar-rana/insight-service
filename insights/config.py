import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


@dataclass(frozen=True)
class Settings:
    redis_url: str = field(default_factory=lambda: _env("REDIS_URL", "redis://localhost:6379/0"))
    tenants_file: str = field(default_factory=lambda: _env("TENANTS_FILE", "tenants.json"))

    dedup_ttl_seconds: int = 24 * 3600
    attribution_window_seconds: int = 7 * 24 * 3600
    counter_ttl_seconds: int = 90 * 24 * 3600

    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET", "dev-only-secret-change-me-0123456789"))
    jwt_algorithm: str = "HS256"
    cache_ttl_seconds: int = field(default_factory=lambda: int(_env("CACHE_TTL_SECONDS", "30")))
    max_query_days: int = 90


class TenantRegistry:
    """Which campaigns belong to which retailer."""

    def __init__(self, campaigns: dict[str, list[str]]):
        self._campaigns = {tenant: frozenset(ids) for tenant, ids in campaigns.items()}

    @classmethod
    def from_file(cls, path: str) -> "TenantRegistry":
        raw = json.loads(Path(path).read_text())["tenants"]
        return cls({tenant: cfg["campaigns"] for tenant, cfg in raw.items()})

    def owns_campaign(self, tenant_id: str, campaign_id: str) -> bool:
        return campaign_id in self._campaigns.get(tenant_id, ())