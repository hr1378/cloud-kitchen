# Operational Runbooks

## DLQ replay (poison messages)

Symptoms: `GET /api/v1/admin/events/lag` shows consumer lag growing;
`/admin/events/dead-letters?pending=true` lists failures.

1. Inspect `error` + `payload` on the dead letter — is it a code bug or bad data?
2. Fix root cause (deploy fix, or correct the data).
3. `POST /api/v1/admin/events/dead-letters/:id/replay` — requeues the event;
   inbox dedup row is cleared so the consumer reprocesses it.
4. Verify lag drains: `GET /admin/events/lag` → `lag: 0`.

## Stuck orders

Scheduler logs `stuck-orders alert: N orders in PREPARING/READY > 60m`.

1. `SELECT * FROM orders WHERE status IN ('PREPARING','READY') AND updated_at < now() - interval '60 min'`
2. Contact kitchen; if abandoned, `POST /orders/:id/transition {"to_status":"CANCELLED"}`
   as admin — auto-refunds payment + restocks.

## Abandoned PENDING orders

Scheduler auto-fails PENDING orders older than the configured checkout hold
(75 minutes by default), releasing reserved stock and expiring an active Stripe
Checkout session.

## Redis outage

- Cart reads/saves and checkout fail closed with `503`; cart data is not backed
  by PostgreSQL. Restore Redis/AOF before accepting orders.
- Login fails closed with `503` because the login rate limiter requires Redis.
- SSE continues via DB poll.
- Outbox relay loses transport → outbox rows accumulate unpublished;
  on Redis recovery they flush automatically. Check `unpublished_outbox`.

## Broker (Pub/Sub) outage — EVENT_BUS=gcp

Checkout unaffected (outbox is in Postgres). Relay retries with backoff;
monitor `unpublished_outbox` count. Consumers keep draining the outbox table
directly, so projections continue even if the broker is down.

## Projection rebuild

```bash
cd backend && .venv/bin/python -m app.workers.backfill
```
Recomputes `kitchen_order_stats` from `orders`. Safe to run anytime
(truncates + rebuilds). Notifications are NOT rebuilt — check
`notifications.status='PENDING'` and let the scheduler retry.

## Daily stock reset

`scheduler.reset_daily_stock()` zeroes `menu_items.sold_today` once per UTC
day (Redis marker prevents double-run). If it fails, run manually:

```sql
UPDATE menu_items SET sold_today = 0 WHERE sold_today > 0;
```

## Graceful shutdown

SIGTERM → Flask finishes in-flight requests (dev server: immediate; put
behind gunicorn `--graceful-timeout` in prod). Workers: relay/consumer commit
per batch — restart is safe; cursor resumes mid-stream. Idempotency-Key
records make client retries safe across deploys.
