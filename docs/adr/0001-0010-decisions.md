# ADRs — Architecture Decision Records

## ADR-0001: Modular monolith first, outbox now

**Status**: accepted
**Context**: Checklist asks for both monolith boundaries and microservices.
**Decision**: Single Flask app with explicit bounded contexts; cross-context
communication only via the transactional outbox. Workers are separate
*processes* (relay/consumer/scheduler) sharing the codebase.
**Consequences**: One deployable, one DB — but the seams (outbox, per-context
tables, consumer-per-projection) are exactly what a microservice split needs.
Splitting later = move tables + point consumers at the new service's topic.

## ADR-0002: PostgreSQL outbox instead of direct broker publish

**Status**: accepted
**Context**: Dual-write (DB commit + publish) loses events on crash.
**Decision**: Write `outbox_events` in the same transaction as the state
change; a relay publishes asynchronously (at-least-once).
**Consequences**: +1 table, relay latency (~500ms poll), but no lost events
and broker outages don't block checkout. Exactly-once is *not* claimed —
dedup happens consumer-side via `inbox_events`.

## ADR-0003: Optimistic version + row locks, not distributed locks, for order transitions

**Status**: accepted
**Context**: Two staff advancing the same order concurrently.
**Decision**: `SELECT … FOR UPDATE` inside the transition + `version` column
checked when client supplies `expected_version`. Redis locks (`locks.py`)
exist for operations needing lease semantics (e.g. scheduled job claiming),
with ownership tokens and safe release — but the order aggregate doesn't need
them because the DB row is the natural serialization point.
**Consequences**: DB is the coordination point for inventory/payments/delivery
claims (strong consistency where it matters); Redis locks reserved for
cross-resource workflows.

## ADR-0004: SSE + DB poll fallback instead of pure WebSockets

**Status**: accepted
**Context**: Real-time order tracking and kitchen display.
**Decision**: SSE (unidirectional server→client) with a Redis pub/sub wakeup
plus a 2s DB poll fallback. WebSockets add bidirectional complexity we don't
need; the poll guarantees correctness even when `EVENT_BUS=gcp` (no local
pub/sub) or Redis is down.
**Consequences**: Simpler reconnect semantics (EventSource auto-reconnects),
missed-event recovery is free (snapshot + `order_events.id` cursor). Cost:
~1 query/2s/connection — fine at MVP scale, revisit with a push service at
~5k concurrent streams.

## ADR-0005: Mock payments behind a 2-function interface

**Status**: accepted (temporary)
**Context**: Real PSP integration (Stripe) needs keys, webhooks, PCI scope.
**Decision**: `services/payments.py` exposes `charge()`/`refund()`; mock
implementation records CAPTURED/REFUNDED synchronously. Order/payment state
transitions, idempotency, and refund-on-cancel are fully implemented and
tested against the mock.
**Consequences**: Swap point is isolated; webhook signature verification +
replay protection must be added with the real provider (see threat model).

## ADR-0006: ILIKE + JSONB search, Postgres geo via haversine

**Status**: accepted (MVP)
**Context**: Search by dish/cuisine/diet/price; coverage by lat/lng.
**Decision**: `ILIKE` on name/description, JSONB `@>` for dietary/cuisine
tags, bounding-box prefilter + haversine for geo. Cached via cache-aside.
**Consequences**: Fine to ~100k items. Beyond that: Typesense/Elastic for
text, PostGIS `geography` + GiST index for geo — schema already carries
`latitude/longitude/service_radius_km`.
