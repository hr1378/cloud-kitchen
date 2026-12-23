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
| Tests    | pytest — 28 tests (orders, API/RBAC, carts, messaging, concurrency) |

## Quick start (development)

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
cd ../frontend && npm install && npx ng serve --host 0.0.0.0   # http://localhost:4200
# `ng serve` proxies /api and /static to Flask on :8000 (proxy.conf.json).
```

### Development reverse proxy + load balancer

`infra/nginx` (nginx) is an optional development entrypoint at **http://localhost:8080**:

- `/api/*`, `/static/*` → two gunicorn API replicas (`api-a`, `api-b`),
  round-robin; `X-Upstream` response header shows which replica served
- SSE streams (`/api/v1/stream/*`) get `proxy_buffering off` + long timeouts
- everything else → the Angular dev server on the host (`:4200`)

When using `ng serve`, `/api` is proxied to Flask on port 8000. The frontend
uses the current origin outside port 4200. The containerized replicas run Gunicorn;
the host `python run.py` dev server on `:8000` still works independently.
Prometheus scrapes both replicas (`cloudkitchen-api-a/b` jobs) plus the
host dev server.

### Observability (included in `infra/docker-compose.yml`)

| UI | URL | Credentials |
|----|-----|-------------|
| Grafana | http://localhost:3000 | `admin` / `admin` |
| Prometheus | http://localhost:9090 | — |
| API metrics | http://localhost:8000/metrics | Prometheus text (RED: req rate, 5xx, p50/p99) |

Grafana ships with a provisioned **Cloud Kitchen — API & Infra** dashboard
(request rate by route, error rate, latency percentiles, Redis memory/ops,
container logs) plus Loki (logs) and Prometheus datasources. Promtail tails
all Docker container logs into Loki (7-day retention). The Flask API runs on
the host in dev, so its stdout isn't shipped to Loki — containerized workers
(relay, consumer, postgres, redis) are covered; run the API in Docker or add
a file-log shipper for full coverage.

### Demo accounts (seeded)

| Email | Password | Role | Scope |
|---|---|---|---|
| `admin@cloudkitchen.dev` | `admin12345` | admin | everything |
| `ops.admin@cloudkitchen.dev` | `opsadmin12345` | admin | secondary admin / ops lead |
| `kitchen@cloudkitchen.dev` | `kitchen12345` | kitchen_operator | Downtown Kitchen |
| `staff.riverside@cloudkitchen.dev` | `riverside12345` | kitchen_operator | Riverside Kitchen |
| `staff.salad@cloudkitchen.dev` | `salad12345` | kitchen_operator | Salad Central |
| `staff.tokyo@cloudkitchen.dev` | `tokyo12345` | kitchen_operator | Tokyo Lane — Central |
| `staff.tokyo.east@cloudkitchen.dev` | `tokyo12345` | kitchen_operator | Tokyo Lane — Eastside |
| `staff.nonnas@cloudkitchen.dev` | `nonnas12345` | kitchen_operator | Nonna's — Downtown |
| `staff.nonnas.west@cloudkitchen.dev` | `nonnas12345` | kitchen_operator | Nonna's — West End |
| `staff.smokey@cloudkitchen.dev` | `smokey12345` | kitchen_operator | Smokey J's — Riverside |
| `staff.verde@cloudkitchen.dev` | `verde12345` | kitchen_operator | Verde Taqueria — Main |
| `staff.verde.north@cloudkitchen.dev` | `verde12345` | kitchen_operator | Verde Taqueria — North |
| `chef.downtown@cloudkitchen.dev` | `chef12345` | chef | Downtown Kitchen (queue only) |
| `chef.riverside@cloudkitchen.dev` | `chef12345` | chef | Riverside Kitchen (queue only) |
| `chef.salad@cloudkitchen.dev` | `chef12345` | chef | Salad Central (queue only) |
| `chef.tokyo@cloudkitchen.dev` | `chef12345` | chef | Tokyo Lane — Central (queue only) |
| `chef.nonnas@cloudkitchen.dev` | `chef12345` | chef | Nonna's — Downtown (queue only) |
| `chef.nonnas.west@cloudkitchen.dev` | `chef12345` | chef | Nonna's — West End (queue only) |
| `chef.smokey@cloudkitchen.dev` | `chef12345` | chef | Smokey J's — Riverside (queue only) |
| `chef.verde@cloudkitchen.dev` | `chef12345` | chef | Verde Taqueria — Main (queue only) |
| `partner@cloudkitchen.dev` | `partner12345` | delivery_partner | e-bike courier (max 3) |
| `partner.scooter@cloudkitchen.dev` | `partner12345` | delivery_partner | scooter courier (max 4) |
| `partner.car@cloudkitchen.dev` | `partner12345` | delivery_partner | car courier (max 6) |
| `partner.bike@cloudkitchen.dev` | `partner12345` | delivery_partner | bike courier (max 2) |
| `customer@cloudkitchen.dev` | `customer12345` | customer | fresh / guest checkout |
| `ana@cloudkitchen.dev` | `ana12345` | customer | order history + live delivery |
| `bob@cloudkitchen.dev` | `bob12345` | customer | order history (BBQ/Pasta/Salad) |
| `cy@cloudkitchen.dev` | `cy12345` | customer | order history (3 restaurants) |
| `dana@cloudkitchen.dev` | `dana12345` | customer | order history (3 restaurants) |
| `eve@cloudkitchen.dev` | `eve12345` | customer | healthy orders + active `PREPARING` |
| `farid@cloudkitchen.dev` | `farid12345` | customer | multi-kitchen + active `READY` |
| `gina@cloudkitchen.dev` | `gina12345` | customer | saved Redis cart + `CANCELLED` order |

UI areas: `/` browse · `/restaurants` directory · `/search` · `/cart` · `/orders/:id` tracking ·
`/login` (role tabs: customer / employee / delivery partner + demo quick sign-in) ·
`/kitchen/:id` ops queue (staff login required) · `/partner` delivery portal ·
`/dashboard` management analytics (admin) · `/admin` (users/roles, partners, DLQ, lag).

The admin dashboard can embed a Looker Studio report. Set `lookerStudioEmbedUrl`
in `frontend/src/environments/environment.prod.ts` to the report's secure embed
URL, then rebuild the frontend. The URL must use
`https://lookerstudio.google.com/embed/reporting/...`. Without a valid URL, the
existing API-backed dashboard is shown. The report must already have a BigQuery
data source; this repository does not currently replicate PostgreSQL data to
BigQuery.

## API (v1)

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/v1/auth/register` `/login` `/logout` | Account + bearer token |
| GET | `/api/v1/auth/me` | Current user `{id,email,role}` |
| GET | `/api/v1/kitchens` `/kitchens/:id` | Catalog |
| GET | `/api/v1/menus/kitchens/:id` | Menu tree |
| POST | `/api/v1/orders/quote` | Price a cart |
| GET/PUT | `/api/v1/orders/cart` | Signed-in customer's Redis cart |
| POST | `/api/v1/orders` | Signed-in checkout from saved cart — `Idempotency-Key` supported |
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
- `docs/deployment-selfhosted.md` — production Docker Compose + Supabase deployment

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/ -q   # 28 tests
```
Covers: pricing/options, state machine, optimistic locking, stock limits,
cancel refund+restock, promos, delivery claim race (threads), auth/RBAC/IDOR,
idempotent checkout, login rate limit, search/geo, outbox/inbox/DLQ/backfill.

## Not yet implemented (honest gaps)

- Real payments use Stripe-hosted Checkout in production. Configure the API
  key and webhook signing secret in the deployment environment.
- Real notification delivery (SES/FCM/Twilio) — records + retry loop exist
- Read replicas, `order_events` partitioning, PostGIS (haversine used instead)
- OpenTelemetry tracing, Prometheus exporter (RED metrics endpoint exists)
- Terraform/CDK for GCP; chaos testing; k6 load baselines
