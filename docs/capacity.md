# Capacity & Workload Estimates (MVP → growth)

Assumptions: single metro launch, ~50 kitchens, ~500 SKUs, USD only.

| Metric | MVP target | 10× target |
|---|---|---|
| Registered users | 50k | 500k |
| Peak orders/hour | 200 (~0.06 OPS) | 5,000 (~1.4 OPS) |
| Peak concurrent users (browse) | 2,000 | 20,000 |
| SSE connections | ~500 | ~5,000 |
| Outbox events/day | ~10k | ~250k |
| Orders table growth | ~50 MB/yr | ~1.2 GB/yr |

## Bottleneck analysis (in order)

1. **Postgres writes** — order checkout is the hot path. At MVP scale a
   single primary is plenty (≈10 writes/sec peak). Mitigations at scale:
   read replica for `GET /orders`, `GET /kitchens`, search; partition
   `orders`/`order_events` by `created_at` month beyond ~50M rows.
2. **SSE connections** — each holds a thread + 2s DB poll. Flask dev server
   caps ~10 threads; production needs gunicorn `gthread`/`gevent` workers or
   move realtime to a dedicated push service. Redis pub/sub fan-out already
   exists — the DB poll is only a fallback.
3. **Redis** — pub/sub + cache + locks are trivial at this scale
   (<1% of Memorystore capacity).
4. **Angular hosting** — static assets behind CDN; API calls are the only
   dynamic traffic.

## Scaling strategy

- **API**: stateless → horizontal behind LB. Any instance serves any
  request (no sticky sessions; SSE reconnects are cheap).
- **Workers**: relay scales horizontally (SKIP LOCKED). Consumers scale by
  running N processes with the same `--name`? No — partition by
  `ordering_key` (order_id hash) if a single consumer saturates; for MVP
  one process per consumer name suffices.
- **DB**: pool_size 10 + overflow 20 per process; with 4 API replicas ≈
  120 connections — well under Postgres defaults. Read replica for
  catalog/search reads when write load grows.
- **Queue smoothing**: outbox decouples checkout latency from downstream
  work — bursts are absorbed by consumer polling rate.

## SLOs (proposed)

- Checkout p95 < 800ms, error rate < 0.5%
- Order event visibility (SSE) < 3s p95
- Consumer lag < 30s p95
- API availability 99.9% (error budget ≈ 43min/month)

See `docs/runbooks.md` for alert→action mapping.
