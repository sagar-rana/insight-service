import json
import logging
import sys
import time
from datetime import datetime

from flask import Flask, Response, abort, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from redis import Redis
from werkzeug.exceptions import HTTPException

from insights.auth import require_tenant
from insights.config import Settings, TenantRegistry
from insights.keys import Metric
from insights.service import InsightsError, InsightsService, TTLCache

REQUESTS = Counter("http_requests_total", "HTTP requests", ["endpoint", "status"])
LATENCY = Histogram("http_request_seconds", "HTTP request latency", ["endpoint"])

log = logging.getLogger("access")
log.addHandler(logging.StreamHandler(sys.stdout))
log.setLevel(logging.INFO)
log.propagate = False


def _parse_ts(name: str) -> datetime | None:
    raw = request.args.get(name)
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        abort(400, description=f"'{name}' must be an ISO-8601 timestamp")


def create_app(settings: Settings | None = None, tenants: TenantRegistry | None = None, redis: Redis | None = None) -> Flask:
    settings = settings or Settings()
    if not settings.jwt_secret:
        raise RuntimeError("JWT_SECRET is not set")    
    if redis is None:
        redis = Redis.from_url(settings.redis_url)
    service = InsightsService(
        redis=redis,
        tenants=tenants or TenantRegistry.from_file(settings.tenants_file),
        cache=TTLCache(settings.cache_ttl_seconds),
        max_query_days=settings.max_query_days,
    )

    app = Flask("insights")
    app.extensions["settings"] = settings

    def serve(campaign_id: str, metric: Metric):
        try:
            result = service.unique_customers(g.tenant_id, campaign_id, metric, _parse_ts("from"), _parse_ts("to"))
        except InsightsError as exc:
            abort(exc.status_code, description=exc.detail)
        return jsonify(result)

    @app.get("/ad/<campaign_id>/clicks")
    @require_tenant
    def clicks(campaign_id):
        return serve(campaign_id, Metric.CLICKS)

    @app.get("/ad/<campaign_id>/impressions")
    @require_tenant
    def impressions(campaign_id):
        return serve(campaign_id, Metric.IMPRESSIONS)

    @app.get("/ad/<campaign_id>/clickToBasket")
    @require_tenant
    def click_to_basket(campaign_id):
        return serve(campaign_id, Metric.CLICK_TO_BASKET)

    @app.get("/health")
    def health():
        try:
            redis.ping()
        except Exception as exc:  # noqa: BLE001
            return jsonify(status="down", error=str(exc)), 503
        return jsonify(status="ok")

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

    @app.before_request
    def start_timer():
        g.started = time.perf_counter()

    @app.after_request
    def record(response):
        elapsed = time.perf_counter() - g.get("started", time.perf_counter())
        # route template, not raw path, so campaign ids don't blow up metric cardinality
        endpoint = request.url_rule.rule if request.url_rule else "unmatched"
        REQUESTS.labels(endpoint, str(response.status_code)).inc()
        LATENCY.labels(endpoint).observe(elapsed)
        log.info(json.dumps({
            "method": request.method,
            "path": request.path,
            "status": response.status_code,
            "latency_ms": round(elapsed * 1000, 2),
            "tenant": g.get("tenant_id"),
        }))
        return response

    @app.errorhandler(HTTPException)
    def json_errors(exc):
        return jsonify(detail=exc.description), exc.code

    return app