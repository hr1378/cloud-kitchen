# Cloud Kitchen — Architecture

## Context diagram

```
┌────────────┐   HTTPS/SSE    ┌──────────────────────────────────────────┐
│  Angular   │ ─────────────► │  Flask API (stateless, /api/v1)          │
│  SPA :4200 │ ◄───────────── │  ┌──────────┐ ┌──────────┐ ┌───────────┐ │
└────────────┘   JSON + SSE   │  │ catalog  │ │ ordering │ │ kitchen-  │ │
                              │  │  (menus) │ │ (orders) │ │ ops/delivery│
                              │  └──────────┘ └──────────┘ └───────────┘ │
                              │         │            │          │        │
                              │         ▼            ▼          ▼        │
                              │   ┌─────────────────────────────────┐   │
                              │   │ PostgreSQL (system of record)   │   │
                              │   │ orders, menus, outbox, inbox,   │   │
                              │   │ DLQ, projections, auth, audit   │   │
                              │   └─────────────────────────────────┘   │
                              │         │ outbox relay (SKIP LOCKED)    │
                              │         ▼                               │
                              │   Redis pub/sub ──► consumers ──► read  │
                              │   (local)         (inbox dedup,        │
                              │                    retries, DLQ)        │
                              └──────────────────────────────────────────┘
```

## Component view

| Component | Responsibility | Scaling |
|---|---|---|
| `app/api/v1/*` | HTTP surface: auth, catalog, orders, delivery, search, admin, SSE | horizontal (stateless) |
| `app/services/*` | Domain logic: pricing, order aggregate, delivery, RBAC, cache, locks | in-process |
| `app/workers/relay.py` | Drains `outbox_events` → bus; multi-replica safe via `FOR UPDATE SKIP LOCKED` | horizontal |
| `app/workers/consumer.py` | Per-consumer-name poll loop: cursor + inbox dedup + retry/DLQ | one process per consumer name |
| `app/workers/scheduler.py` | Cron-like jobs: stale-order expiry, stock reset, notification retries, stuck detection | single replica (Redis lock recommended for multi) |
| Postgres | System of record for all aggregates | primary + (prod) read replica |
| Redis | Pub/sub transport, cache-aside, locks, rate limits | Memorystore in prod |

## Bounded contexts (modular monolith → microservice path)

- **catalog**: brands, kitchens, menus, items, options, promotions, dietary tags
- **ordering**: orders, items, payments, idempotency keys, state machine
- **kitchen-ops**: queue reads, capacity, stats projection
- **delivery**: partners, deliveries, dispatch/claim
- **messaging**: outbox, inbox, cursors, failures, dead letters
- **identity**: users, tokens, roles, audit log
- **notifications**: notification records + retry

Each context owns its tables. In the monolith they share one DB; the
migration path to database-per-service is: move a context's tables to its
own schema/DB, keep the outbox as the only cross-context channel (already
the case for order→stats/delivery/notification side effects).

## Consistency boundaries

- **Strong (single txn)**: order + items + payment + stock decrement +
  promo usage + outbox row + idempotency record. All-or-nothing.
- **Strong (row lock)**: order transitions (`SELECT … FOR UPDATE` +
  optimistic `version`), delivery claim/assign, promo `used_count` guarded
  UPDATE, stock `sold_today` guarded UPDATE.
- **Eventually consistent**: `kitchen_order_stats` projection, notifications,
  search results (cache), delivery creation backstop via consumer.

## Event flow

```
order_service.transition_order ──► outbox_events (same txn)
        │
        ▼  relay (at-least-once)
   Redis pub/sub  ──►  consumers (inbox dedup by event_id)
        │                    │
        │                    ├─ kitchen-stats → kitchen_order_stats
        │                    ├─ notifications → notifications table
        │                    └─ (delivery creation is synchronous; consumer is backstop)
        ▼
   SSE streams (DB poll fallback every 2s)
```

## Failure modes & recovery

| Failure | Behavior |
|---|---|
| Redis down | Cart and login fail closed; SSE falls back to DB poll; outbox remains durable in Postgres |
| Relay down | Outbox accumulates; relay drains on restart (no loss) |
| Consumer crash | Cursor + inbox resume; `consumer_failures` retry with backoff |
| Poison event | 5 attempts → `dead_letters`; replay via admin API |
| Projection wrong | `python -m app.workers.backfill` rebuilds from orders |
| Stuck order | scheduler logs `stuck-orders` alert >60min in PREPARING/READY |
| Abandoned checkout | scheduler fails PENDING orders after the Stripe checkout hold expires |

## API surface (v1)

`/auth/*` · `/kitchens`, `/menus/kitchens/:id` · `/orders` (+`/quote`,
`/:id/transition`, `/kitchen/:id/queue`) · `/stream/orders/:id`,
`/stream/kitchens/:id` (SSE) · `/search`, `/search/kitchens/near` ·
`/delivery/*` (partner self-service + dispatch) · `/admin/*` (users/roles,
partners, DLQ, lag, stats — admin role only)

Full spec: `docs/openapi.yaml`. Errors are uniform:
`{"error": {"code": "...", "message": "..."}}`.
