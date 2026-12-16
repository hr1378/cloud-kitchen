# Cloud Kitchen Platform

Multi-kitchen food ordering platform: Angular customer/kitchen/partner/admin UI +
Flask REST API + PostgreSQL + Redis (pub/sub realtime) + transactional
outbox/inbox messaging, deployable to GCP (Cloud Run + Cloud SQL + Memorystore +
Pub/Sub).

## Stack

| Layer    | Tech |
|----------|------|
| Frontend | Angular 22 (standalone components, signals) |
| API      | Flask 3, SQLAlchemy 2, Alembic migrations |
| DB       | PostgreSQL 16 |
| Cache / locks / rate limits | Redis 7 |
| Events   | Transactional outbox → Redis pub/sub locally; `EVENT_BUS=gcp` → Cloud Pub/Sub |
| Realtime | Server-Sent Events (`/api/v1/stream/...`) |
| Workers  | `app/workers/`: outbox relay, consumers, scheduler |
| Tests    | pytest — 23 tests (orders, API/RBAC, messaging, concurrency) |

## Quick start

```bash
# 1. Infrastructure (Postgres on :5433, Redis on :6379)
docker compose -f infra/docker-compose.yml up -d

# 2. Backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
flask --app wsgi db upgrade
python seed.py                 # catalog + demo users + sample orders
python run.py                  # http://localhost:8000

# 3. Workers (separate processes — the "services")
.venv/bin/python -m app.workers.relay                              # outbox -> bus
.venv/bin/python -m app.workers.consumer --name kitchen-stats      # stats projection
.venv/bin/python -m app.workers.consumer --name notifications      # notification outbox
.venv/bin/python -m app.workers.scheduler                          # expiry/reset/alerts
# or: docker compose -f infra/docker-compose.yml up -d relay consumer

# 4. Frontend
cd ../frontend && npm install && npx ng serve   # http://localhost:4200
```

### Demo accounts (seeded)

| Email | Password | Role | Scope |
|---|---|---|---|
| `admin@cloudkitchen.dev` | `admin12345` | admin | everything |
| `kitchen@cloudkitchen.dev` | `kitchen12345` | kitchen_operator | Downtown Kitchen |
| `staff.tokyo@cloudkitchen.dev` | `tokyo12345` | kitchen_operator | Tokyo Lane — Central |
| `staff.nonnas@cloudkitchen.dev` | `nonnas12345` | kitchen_operator | Nonna's — Downtown |
| `staff.verde@cloudkitchen.dev` | `verde12345` | kitchen_operator | Verde Taqueria — Main |
| `chef.downtown@cloudkitchen.dev` | `chef12345` | chef | Downtown Kitchen (queue only) |
| `chef.tokyo@cloudkitchen.dev` | `chef12345` | chef | Tokyo Lane — Central (queue only) |
| `chef.nonnas@cloudkitchen.dev` | `chef12345` | chef | Nonna's — Downtown (queue only) |
| `chef.verde@cloudkitchen.dev` | `chef12345` | chef | Verde Taqueria — Main (queue only) |
| `partner@cloudkitchen.dev` | `partner12345` | delivery_partner | delivery portal |
| `customer@cloudkitchen.dev` | `customer12345` | customer | guest checkout |
| `ana@cloudkitchen.dev` | `ana12345` | customer | order history (3 restaurants) |
| `bob@cloudkitchen.dev` | `bob12345` | customer | order history (3 restaurants) |
| `cy@cloudkitchen.dev` | `cy12345` | customer | order history (3 restaurants) |
| `dana@cloudkitchen.dev` | `dana12345` | customer | order history (3 restaurants) |

UI areas: `/` browse · `/restaurants` directory · `/search` · `/cart` · `/orders/:id` tracking ·
`/login` (role tabs: customer / employee / delivery partner + demo quick sign-in) ·
`/kitchen/:id` ops queue (staff login required) · `/partner` delivery portal ·
`/dashboard` management analytics (admin) · `/admin` (users/roles, partners, DLQ, lag).

## API (v1)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/auth/register` `/login` `/logout` | Account + bearer token |
| GET | `/api/v1/auth/me` | Current user `{id,email,role}` |
| GET | `/api/v1/kitchens` `/kitchens/:id` | Catalog |
| GET | `/api/v1/menus/kitchens/:id` | Menu tree |
| POST | `/api/v1/orders/quote` | Price a cart |
| POST | `/api/v1/orders` | Checkout — `Idempotency-Key` header supported |
| GET | `/api/v1/orders` `/:id` | History / detail (owner or staff; IDOR→404) |
| POST | `/api/v1/orders/:id/cancel` | Cancel → refund + restock |
| POST | `/api/v1/orders/:id/transition` | State machine (staff roles) |
| GET | `/api/v1/orders/kitchen/:id/queue` | Prep queue (staff) |
| GET | `/api/v1/stream/orders/:id` `/stream/kitchens/:id` | SSE realtime |
| GET | `/api/v1/search` `/search/kitchens/near` | Full-text/diet/geo search |
| GET/POST | `/api/v1/delivery/*` | Partner claim/transition, dispatch assign |
| GET/POST | `/api/v1/admin/*` | Users/roles, partners, DLQ, lag, stats (admin) |
| GET | `/healthz` `/readyz` `/metrics` | Probes + RED metrics |

Full contract: **`docs/openapi.yaml`**. Errors: `{"error":{"code","message"}}`.

## Order lifecycle

```
PENDING → CONFIRMED → PREPARING → READY → OUT_FOR_DELIVERY → DELIVERED
   └────────── CANCELLED / FAILED (any non-terminal state)
```

- Server-side repricing; option validation; `daily_stock_limit` guarded
  UPDATEs; kitchen capacity check; `version` optimistic locking.
- READY creates a `Delivery` (UNASSIGNED) in the same transaction; partners
  claim race-safely (`FOR UPDATE`); DELIVERED completes the order.
- Promotions: percent/fixed discount, min-subtotal, usage window,
  `max_uses` guarded increment — all validated server-side at quote+checkout.

## Messaging (at-least-once, idempotent)

```
order_service ──same txn──> outbox_events ──relay──> Redis pub/sub
      │                                              │
      │                                    consumers (inbox dedup,
      │                                    cursor, exp-backoff, DLQ)
      ▼
kitchen_order_stats (CQRS read model) · notifications · delivery backstop
```

- Envelope: `{event_id, type, version, occurred_at, ordering_key=order_id, data}`
- Consumers: `kitchen-stats`, `notifications` — add more via `handlers.py`.
- DLQ replay: `POST /api/v1/admin/events/dead-letters/:id/replay`.
- Rebuild projections: `.venv/bin/python -m app.workers.backfill`.
- Lag: `GET /api/v1/admin/events/lag`.

## Docs

- `docs/architecture.md` — components, consistency boundaries, failure modes
- `docs/openapi.yaml` — API contract
- `docs/adr/` — decision records (outbox, locks vs versioning, SSE, payments, search)
- `docs/capacity.md` — workload estimates & scaling path
- `docs/runbooks.md` — DLQ replay, stuck orders, Redis/broker outage, rebuilds
- `docs/threat-model.md` — controls + pre-production gaps
- `docs/deployment-gcp.md` — Cloud Run/SQL/Memorystore/Pub/Sub deploy guide

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/ -q   # 23 tests
```
Covers: pricing/options, state machine, optimistic locking, stock limits,
cancel refund+restock, promos, delivery claim race (threads), auth/RBAC/IDOR,
idempotent checkout, login rate limit, search/geo, outbox/inbox/DLQ/backfill.

## Not yet implemented (honest gaps)

- Real payments (Stripe) — `services/payments.py` is a 2-function swap point;
  webhooks + signature verification required
- Real notification delivery (SES/FCM/Twilio) — records + retry loop exist
- Per-kitchen operator scoping (operators currently see all kitchens' queues)
- Read replicas, `order_events` partitioning, PostGIS (haversine used instead)
- OpenTelemetry tracing, Prometheus exporter (RED metrics endpoint exists)
- Terraform/CDK for GCP; chaos testing; k6 load baselines
