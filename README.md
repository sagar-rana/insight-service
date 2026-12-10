# insight-service

Insights API for the retailer's campaign dashboards. It gives the no. of unique customers per ad campaign:

- `GET /ad/{campaignID}/impressions` - unique customers who saw the ad
- `GET /ad/{campaignID}/clicks` - unique customers who clicked it
- `GET /ad/{campaignID}/clickToBasket` - unique customers who added the product to cart after clicking

Optional `from` / `to` query params (max 90 days). Default is the last 24 hours.

This repo is the core of the design: the event processing logic and the API that reads its output.

## Design

[Architecture](docs/architecture.png) - end-to-end data flow (numbered), assumptions, capacity, cost and
cross-cutting concerns (security, observability, multi-tenancy, scaling, resilience).

![Architecture](docs/architecture.png)

[Deployment](docs/deployment.png) - one regional cell in Mumbai (ap-south-1): VPC across 3 AZs, public /
private-app / private-data subnets, managed services.

![Deployment](docs/deployment.png)

## How it works

`insights/processor.py` takes one event at a time. It drops duplicates by `event_id`, remembers the last ad click
per user and product for 7 days, and adds the user to an hourly HyperLogLog in Redis (bucketed by event time).
An add-to-cart for a product the user clicked counts as click-to-basket.

`insights/api.py` reads those HyperLogLogs. The tenant comes from the JWT, and asking for another tenant's campaign
returns 404. A range query is one `PFCOUNT` over all its hour keys, which gives the union, so a shopper seen in
several hours is counted once. Counts are cached for 30 seconds.

## Run

```bash
docker compose up --build -d
docker compose exec api python seed.py
TOKEN=$(docker compose exec -T api python make_token.py flipkart)

curl -H "Authorization: Bearer $TOKEN" localhost:8081/ad/C7/impressions
curl -H "Authorization: Bearer $TOKEN" localhost:8081/ad/C7/clicks
curl -H "Authorization: Bearer $TOKEN" localhost:8081/ad/C7/clickToBasket
```

Expected: impressions 3, clicks 2 (the retried click counts once), clickToBasket 1 (only u1 clicked before adding to cart).

```json
{
  "campaignId": "C7",
  "metric": "clicks",
  "uniqueCustomers": 2,
  "from": "2026-12-09T08:50:11+00:00",
  "to": "2026-12-10T08:50:11+00:00",
  "source": "redis",
  "approximate": true,
  "isFinal": false,
  "asOf": "2026-12-10T08:50:11+00:00"
}
```

`approximate` is true because HyperLogLog has about 0.8% error. `isFinal` would be set by the nightly batch job.

Also: `/health` (pings Redis) and `/metrics` (Prometheus). Every request is logged as one JSON line.

## In the design, not in this code

- Collector behind CloudFront + WAF: API key to tenant, schema check, per-tenant rate limiting (429)
- Kafka (MSK) between collector and processor, with a DLQ topic for bad events
- Flink running the processor logic with RocksDB state and checkpoints; here `EventProcessor` is called directly.
  In production it sits inside the Kafka/Flink consumer, and offsets are committed only after `handle()` returns.
  The dedup marker is written after the writes and the writes are idempotent, so a replay can't lose or double count.
- Query router: ranges inside the last 24 hours go to Redis, up to 90 days to ClickHouse, and anything older
  (reports and exports, not this API) to Snowflake. In production Redis keeps its keys for 48 hours, not 24, as a
  buffer: a "last 24h" query rounds down to the hour, late events still land in older buckets, and ClickHouse
  needs time to catch up. Here, with no ClickHouse, Redis keeps keys for 90 days and serves every range.
- Snowflake + nightly Spark as the source of truth; it overwrites ClickHouse and sets `isFinal`
