# Self-hosted deployment

This deployment targets one Linux host running Docker Compose, a Supabase
PostgreSQL project, and TLS certificates for the public app hostname. It keeps
PostgreSQL external, runs Redis privately with persistent storage, serves the
Angular production build through nginx, and starts Gunicorn plus background
workers. The development Compose file is not a production deployment.

## Prerequisites

- Docker Engine and the Compose plugin.
- A Supabase PostgreSQL URI with `sslmode=require`. Prefer a dedicated database
  role with only the privileges the app needs. URL-encode special characters.
- DNS for the app hostname pointed at this host.
- TLS certificate and private key in a host directory as `fullchain.pem` and
  `privkey.pem`.
- Stripe API and webhook secrets from the Stripe Dashboard. Production checkout
  uses hosted Stripe Checkout and verifies webhook signatures before fulfillment.
- Do not run `backend/seed.py` against production. It creates development demo
  accounts and sample records.

## Configure and deploy

```bash
cp infra/.env.production.example infra/.env.production
# Edit infra/.env.production: PUBLIC_ORIGIN, TLS_CERT_DIR, DATABASE_URL,
# STRIPE_SECRET_KEY, and STRIPE_WEBHOOK_SECRET.
docker compose --env-file infra/.env.production \
  -f infra/docker-compose.production.yml config
docker compose --env-file infra/.env.production \
  -f infra/docker-compose.production.yml up -d --build
```

The `migrate` one-shot service applies Alembic migrations before the API and
workers start. Only nginx publishes ports 80/443. Redis, the API, and workers
stay on the Compose network. Redis uses AOF and a named volume; user cart keys
expire after 30 days. Menu uploads use a named volume and should be included in
host backups.

Set `TRUSTED_PROXY_COUNT` to the number of trusted proxies directly in front of
Flask. The provided topology has nginx as the single proxy. Do not publish the
API port or allow clients to reach it around nginx, because `ProxyFix` trusts
forwarded headers. For a CDN or external load balancer, configure the trusted
proxy chain deliberately before deployment.

## Operations

- Check `https://<host>/readyz`; it must report both database and Redis healthy.
- Follow `api`, `migrate`, and worker logs with `docker compose logs -f`.
- Back up Supabase using its managed backup/PITR facility and test restores.
  Back up the Redis volume and `uploads` volume. Redis carts are recoverable
  data, but Redis also carries rate-limit and coordination state.
- For upgrades, build and start the migration service first, verify it exits
  successfully, then roll out API/web. Take a database backup before migrations.
- Rotate `DATABASE_URL` through the environment file or secret manager, then
  recreate the services. Keep `infra/.env.production` out of version control.
- Monitor disk space for Redis AOF and uploads, database pool usage, API 5xx,
  worker lag, Redis memory, and certificate expiry.
- Renew TLS certificates before expiry and restart/reload nginx after renewal;
  automated ACME renewal is not included.
- Restore by bringing up Redis, restoring the volumes, restoring Supabase to a
  recovery point, then starting the Compose stack and checking readiness.

## Stripe webhook setup

Register `https://<host>/api/v1/payments/stripe/webhook` in the Stripe Dashboard
and subscribe to `checkout.session.completed`,
`checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`,
and `checkout.session.expired`. Copy the endpoint signing secret to
`STRIPE_WEBHOOK_SECRET`. Test the complete flow with Stripe test keys before
switching to live keys.
