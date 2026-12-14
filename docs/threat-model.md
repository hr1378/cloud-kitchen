# Threat Model (MVP)

## Assets

Order/payment data, user credentials, customer addresses, kitchen ops
capability (queue control), delivery assignments, promo codes.

## Trust boundaries

- Internet → Angular SPA → Flask API (only public surface)
- API → Postgres / Redis / Pub-Sub (private network in prod)
- Workers → same DB (trusted internal)

## Implemented controls

| Threat | Control |
|---|---|
| Credential stuffing / brute force | bcrypt-class hashing (pbkdf2), 30-day opaque tokens (SHA-256 at rest), login rate limit 10/5min/IP (Redis), token revocation |
| IDOR (read/cancel others' orders) | `order_belongs_to_customer` object authz; 404 not 403 to avoid enumeration |
| Privilege escalation | Role column + `require_role` on admin/delivery/transition endpoints; role changes admin-only + audited |
| Duplicate checkout / double charge | `Idempotency-Key` header → stored response replay; in-flight → 409 |
| Overselling inventory | Guarded `UPDATE … WHERE sold_today + qty <= limit` (atomic conditional) |
| Double delivery claim | `SELECT … FOR UPDATE` on delivery row; second claimant gets 409 |
| Promo abuse | Server-side validation: window, min subtotal, `max_uses` guarded increment |
| SQL injection | SQLAlchemy ORM/parameterized queries throughout; no raw string SQL from user input |
| XSS | Angular default escaping; JSON API only; `X-Content-Type-Options: nosniff` |
| Clickjacking | `X-Frame-Options: DENY` |
| Audit gaps | `admin_audit_log` for role changes, DLQ replays, delivery assigns, refunds |
| Mass assignment | Explicit field whitelisting in serializers; no `**body` into models |

## Known gaps (pre-production checklist)

- **No TLS termination** — deploy behind LB/Cloud Armor with HTTPS; HSTS
  header already conditional on `FORCE_HTTPS`.
- **Secrets in env vars** — move to GCP Secret Manager; add KMS for token
  signing keys when JWT/OIDC is introduced.
- **Payment webhooks** — when Stripe lands: verify signatures, replay
  protection via event-id dedup (inbox pattern already exists), idempotent
  capture/refund.
- **No CSRF tokens** — acceptable for bearer-token SPA (no cookies); do NOT
  switch to cookie auth without CSRF protection.
- **SSE `?token=` query param** — tokens in URLs can leak via logs; prefer
  short-lived stream tickets if this becomes a concern.
- **Bot protection** — Cloud Armor / reCAPTCHA on auth + checkout endpoints.
- **Dependency scanning** — add `pip-audit` + `npm audit` to CI.

## Data protection

- Passwords: Werkzeug pbkdf2 (sha256, salted).
- Tokens: 256-bit random, only SHA-256 hash stored, 30-day expiry, revocable.
- Money: `NUMERIC(12,2)` — no float. Timestamps: `timestamptz` UTC everywhere.
- PII (addresses, phones): plaintext at MVP — encrypt columns or rely on
  disk-level encryption (Cloud SQL) + IAM in prod.
