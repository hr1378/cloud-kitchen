# GCP Deployment Guide

Target architecture for production (checklist §15). Local dev stays on
Docker Compose (`infra/docker-compose.yml`).

## Service mapping

| Component | Local | GCP |
|---|---|---|
| Angular SPA | `ng serve :4200` | Firebase Hosting or Cloud Storage + CDN |
| Flask API | `run.py :8000` | Cloud Run (stateless, `--min-instances 1`) |
| Workers (relay/consumer/scheduler) | `python -m app.workers.*` | Cloud Run Jobs / GCE MIG, or same image with different `CMD` |
| PostgreSQL | compose `postgres:16` | Cloud SQL for PostgreSQL (HA, PITR backups) |
| Redis | compose `redis:7` | Memorystore for Redis |
| Pub/Sub | Redis pub/sub (`EVENT_BUS=redis`) | Cloud Pub/Sub (`EVENT_BUS=gcp`, `PUBSUB_*` env) |
| Menu images | `backend/app/static/food/*.svg` | Cloud Storage bucket + CDN (set `image_url` absolute) |
| Secrets | `.env` | Secret Manager → env vars at deploy |
| CI/CD | — | Cloud Build → Artifact Registry → Cloud Run deploy |

## Infra sketch (gcloud / Terraform notes)

```bash
# 1. Artifact Registry
gcloud artifacts repositories create ck --repository-format=docker --location=us-central1

# 2. Build + push backend image
docker build -t us-central1-docker.pkg.dev/$PROJECT/ck/backend backend/
docker push us-central1-docker.pkg.dev/$PROJECT/ck/backend

# 3. Cloud SQL (private IP)
gcloud sql instances create ck-pg --database-version=POSTGRES_16 \
  --tier=db-custom-2-7680 --region=us-central1 --storage-auto-increase

# 4. Memorystore
gcloud redis instances create ck-redis --size=1 --region=us-central1

# 5. Pub/Sub
gcloud pubsub topics create order-events
gcloud pubsub subscriptions create order-events-sub --topic=order-events

# 6. Deploy API (stateless; SSE needs timeout ≥ 3600s)
gcloud run deploy ck-api --image=... --set-env-vars=DATABASE_URL=...,REDIS_URL=...,EVENT_BUS=gcp,PUBSUB_PROJECT=$PROJECT

# 7. Workers: same image, different command
#   relay:    python -m app.workers.relay
#   consumer: python -m app.workers.consumer --name kitchen-stats
#   consumer: python -m app.workers.consumer --name notifications
#   scheduler: python -m app.workers.scheduler
```

## Required env vars

```
DATABASE_URL=postgresql+psycopg://USER:PASS@/cloudkitchen?host=/cloudsql/PROJECT:REGION:ck-pg
REDIS_URL=redis://MEMORYSTORE_IP:6379/0
EVENT_BUS=gcp
PUBSUB_PROJECT=$PROJECT
PUBSUB_TOPIC=order-events
CORS_ORIGINS=https://app.example.com
PAYMENTS_MOCK=false          # checkout stays unavailable until a PSP is integrated
FORCE_HTTPS=true
TRUSTED_PROXY_COUNT=1        # set to the exact trusted proxy chain
```

## Looker Studio management dashboard

The admin `/dashboard` route embeds a Looker Studio report when
`lookerStudioEmbedUrl` is set in `frontend/src/environments/environment.prod.ts`.
Use the report's secure embed URL, which starts with
`https://lookerstudio.google.com/embed/reporting/`, then rebuild and deploy the
frontend. The report should use a BigQuery data source and its sharing settings
must permit the intended viewers to see it. If no valid embed URL is configured,
the app keeps using its existing `/api/v1/admin/analytics` dashboard.

The application currently stores operational data in PostgreSQL and does not
copy it into BigQuery. Create/populate the BigQuery tables or views used by the
Looker Studio report before switching the dashboard over.

## Ops checklist

- **IAM**: Cloud Run SA → `roles/cloudsql.client`, `roles/pubsub.publisher`,
  `roles/secretmanager.secretAccessor`. Least privilege per worker.
- **Secrets**: DB password, Redis auth, PSP keys in Secret Manager; rotate
  via `gcloud secrets versions add`.
- **Health**: `/healthz` (liveness), `/readyz` (readiness — fails until
  DB+Redis reachable → Cloud Run traffic gating).
- **Autoscaling**: Cloud Run scales API on CPU/concurrency; workers are
  fixed-count (scheduler = 1 replica, consumers = 1 per name at MVP).
- **Backups/DR**: Cloud SQL automated backups + PITR (RPO ≈ 0 with PITR,
  RTO ≈ minutes for failover to replica region). Restore test quarterly.
- **Observability**: Cloud Logging (structured JSON logs already emitted),
  `/metrics` endpoint → Prometheus exporter or Cloud Monitoring agent;
  OpenTelemetry tracing is the documented next step.
- **Frontend**: `ng build` → Firebase Hosting (CDN, TLS, rollback via
  releases) or Cloud Storage static website behind LB.
- **Network**: Serverless VPC connector for Cloud SQL/Redis private IPs;
  Cloud Armor on the LB for rate limiting + WAF rules.
- **Billing**: budget alert + resource cleanup policy on Artifact Registry.

## Not yet automated

Terraform/CDK for the above; blue/green deploys (Cloud Run revisions give
traffic splitting for free); chaos/fault-injection suite (see README §14
gaps — recommend `toxiproxy` in staging).
