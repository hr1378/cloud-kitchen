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
| Credential stuffing / brute force | salted PBKDF2 password hashes, 30-day opaque tokens (SHA-256 at rest), login rate limit 10/5min/IP (Redis, fail-closed), token revocation |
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

- **TLS operations** — self-host Compose terminates TLS when valid certs are
  mounted; operators still own certificate issuance, renewal, and secure key
  storage. GCP deployments must terminate HTTPS at the trusted load balancer.
- **Secrets in env vars** — self-host environment file must be permission
  restricted; use a secret manager where available and rotate credentials.
- **Payments** — Stripe keys stay server-side. Fulfillment depends on verified
  webhook signatures, amount/currency checks, replay protection, and idempotent
  capture/refund handling.
- **No CSRF tokens** — acceptable for bearer-token SPA (no cookies); do NOT
  switch to cookie auth without CSRF protection.
- **SSE `?token=` query param** — tokens in URLs can leak via logs; prefer
  short-lived stream tickets if this becomes a concern.
- **Bot protection** — Cloud Armor / reCAPTCHA on auth + checkout endpoints.
- **Dependency scanning** — CI runs `pip-audit` and `npm audit`; local audit
  results still need network access to the package advisory service.
- **Account recovery** — email verification, password reset, and support-led
  account recovery are not implemented.

## Data protection

- Passwords: Werkzeug pbkdf2 (sha256, salted).
- Tokens: 256-bit random, only SHA-256 hash stored, 30-day expiry, revocable.
- Money: `NUMERIC(12,2)` — no float. Timestamps: `timestamptz` UTC everywhere.
- PII (addresses, phones): plaintext at MVP — encrypt columns or rely on
  disk-level encryption (Cloud SQL) + IAM in prod.
