# Cloud Kitchen Platform

Multi-kitchen food ordering platform: Angular customer/kitchen UI + Flask REST API +
PostgreSQL + Redis (pub/sub for realtime) with a GCP Pub/Sub option for production.

## Stack

| Layer    | Tech |
|----------|------|
| Frontend | Angular 22 (standalone components, signals) |
| API      | Flask 3, SQLAlchemy 2, Alembic migrations |
| DB       | PostgreSQL 16 (Docker) |
| Cache / events | Redis 7 — pub/sub powers SSE realtime locally; `EVENT_BUS=gcp` switches to Google Cloud Pub/Sub |
| Realtime | Server-Sent Events (`/api/v1/stream/...`) |

## Quick start

```bash
# 1. Infrastructure (Postgres on :5433, Redis on :6379)
docker compose -f infra/docker-compose.yml up -d

# 2. Backend (first time: create venv, install deps, migrate, seed)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
flask --app wsgi db upgrade
python seed.py
python run.py            # http://localhost:8000

# 3. Frontend
cd ../frontend
npm install
npx ng serve              # http://localhost:4200
```

Seeded demo data: brands **Urban Bites** (Downtown + Riverside kitchens) and
**Green Bowl Co** (Salad Central). Kitchen ops UI: `http://localhost:4200/kitchen/4`
(kitchen id from the seeded data).

## API (v1)

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/v1/kitchens` | List open kitchens (`?brand=`, `?q=`) |
| GET | `/api/v1/kitchens/:id` | Kitchen + full menu |
| GET | `/api/v1/kitchens/:id/capacity` | Live capacity check |
| GET | `/api/v1/menus/kitchens/:id` | Menu-only payload |
| POST | `/api/v1/orders/quote` | Price a cart (no order created) |
| POST | `/api/v1/auth/register` | Create account → `{token, user}` |
| POST | `/api/v1/auth/login` | Login → `{token, user}` |
| POST | `/api/v1/auth/logout` | Revoke bearer token |
| GET | `/api/v1/auth/me` | Current user (Bearer token) |
| POST | `/api/v1/orders` | Checkout (Bearer token or `X-Customer-Ref` guest) |
| GET | `/api/v1/orders` | Customer order history (`?customer_ref=`) |
| GET | `/api/v1/orders/:id` | Order detail + events + payment |
| POST | `/api/v1/orders/:id/cancel` | Cancel (body: `version`, `reason`) |
| POST | `/api/v1/orders/:id/transition` | State machine transition |
| GET | `/api/v1/orders/kitchen/:id/queue` | Kitchen prep queue |
| GET | `/api/v1/stream/orders/:id` | SSE order tracking |
| GET | `/api/v1/stream/kitchens/:id` | SSE kitchen queue |

Error shape: `{"error": {"code": "...", "message": "..."}}`.

## Order lifecycle

```
PENDING → CONFIRMED → PREPARING → READY → OUT_FOR_DELIVERY → DELIVERED
   └────────── CANCELLED / FAILED (from any non-terminal state)
```

- Transitions enforced in `backend/app/services/order_service.py` (`ORDER_TRANSITIONS`).
- Every transition appends an `order_events` row (audit log) and bumps `orders.version`;
  callers pass `version` for optimistic concurrency (`VERSION_CONFLICT` on mismatch).
- Cancellation refunds the captured payment (mock provider) and restocks `sold_today`.
- Checkout re-prices everything server-side; client prices are never trusted.
- Stock: `menu_items.daily_stock_limit` enforced with guarded atomic UPDATEs.
- Capacity: kitchens reject orders beyond `max_concurrent_orders` (503).

## Money & time

- Money: `NUMERIC(12,2)` columns, serialized as strings in JSON.
- Timestamps: `timestamptz`, UTC everywhere.
- Historical integrity: order items store name/price/options **snapshots**;
  `order_events` is append-only.

## Configuration (env)

| Var | Default | Notes |
|-----|---------|-------|
| `DATABASE_URL` | `postgresql+psycopg://ck:ck@localhost:5433/cloudkitchen` | |
| `REDIS_URL` | `redis://localhost:6379/0` | |
| `EVENT_BUS` | `redis` | `gcp` for Google Cloud Pub/Sub |
| `PUBSUB_PROJECT` / `PUBSUB_TOPIC` | `cloud-kitchen-dev` / `order-events` | |
| `PUBSUB_EMULATOR_HOST` | — | e.g. `localhost:8085` with the compose `gcp` profile |
| `TAX_RATE` | `0.08` | flat MVP rate |
| `PAYMENTS_MOCK` | `true` | swap `services/payments.py` for Stripe etc. |
| `CORS_ORIGINS` | `http://localhost:4200,...` | comma-separated |

## GCP Pub/Sub

Local default uses Redis pub/sub. For the emulator:

```bash
docker compose -f infra/docker-compose.yml --profile gcp up -d pubsub-emulator
# create topic once: curl -X PUT "localhost:8085/v1/projects/cloud-kitchen-dev/topics/order-events"
EVENT_BUS=gcp PUBSUB_EMULATOR_HOST=localhost:8085 python run.py
```

Note: the SSE endpoint always polls the DB as a fallback, so realtime works in
both modes; pub/sub just reduces latency.

## Auth

Email + password → opaque bearer token (SHA-256 hashed at rest, 30-day expiry,
revocable). Authenticated orders are scoped to `customer_ref = user:<id>`;
guests still check out with an anonymous UUID. No RBAC yet — kitchen/admin
roles are the next step. Endpoints: `/api/v1/auth/{register,login,logout,me}`.

## Not yet implemented (next phases)

- RBAC (kitchen-operator, staff, partner, admin) — auth covers customers only
- Real payments (Stripe), promotions engine, per-region taxes
- Delivery partner assignment/routing, geo kitchen search
- Read replicas, partitioning of `order_events`, materialized reporting views
- OpenAPI spec generation (routes currently hand-rolled; contracts in `serializers.py`)
