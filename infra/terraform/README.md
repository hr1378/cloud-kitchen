# Cloud Kitchen — GCP Terraform

Provisions the 5 core GCP services for running the Cloud Kitchen Platform on **Compute Engine** (running the app + Redis 7 as Docker containers) with **Cloud Pub/Sub** (`EVENT_BUS=gcp`) and **BigQuery** for Looker Studio reporting:

1. **Compute Engine** (`compute.tf`, `scripts/startup.sh.tftpl`) — One `debian-12` VM in the configured zone, attached to the `default` network with an ephemeral external IP and an HTTP (`tcp:80`) firewall rule (`http-server` tag). The VM builds and runs the app and Redis as Docker containers (`ck-web` on port 80, `ck-api` on port 8000, `ck-redis` on the internal Docker network, `ck-relay`, `ck-consumer-stats`, `ck-consumer-notifications`, and `ck-scheduler`).
2. **Cloud Pub/Sub** (`pubsub.tf`) — `order-events` topic (`PUBSUB_TOPIC`), ordered subscription `order-events-sub`, and dead-letter topic/subscription `order-events-dlq`.
3. **Cloud SQL for PostgreSQL 16** (`database.tf`) — Private-IP PostgreSQL 16 instance on the `default` network with automated backups + PITR, `cloudkitchen` database, generated app credentials, and an automatic random hex suffix on the instance name to avoid GCP's 1-week name reuse lock.
4. **BigQuery** (`bigquery.tf`) — Single dataset (`cloud_kitchen_analytics`) and `orders` table for Looker Studio reporting, optionally seeded with 10 sample rows (`bigquery_seed_sample_data = true`).
5. **Secret Manager** (`secrets.tf`) — Stores `DATABASE_URL` and Stripe secret placeholders, accessed by the Compute Engine service account (`iam.tf`) with least-privilege IAM roles.

## Usage

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your GCP project_id and environment

terraform init
terraform plan
terraform apply
```

### Staging vs. Production

- **`environment = "staging"` / `"dev"`**: Zonal Cloud SQL, HTTP `PUBLIC_ORIGIN`/`CORS_ORIGINS` using the VM's external IP, and graceful fallback to `PAYMENTS_MOCK=true` when Stripe secrets are empty.
- **`environment = "production"`**: Regional HA Cloud SQL, `FORCE_HTTPS=true`, HTTPS `public_origin`, and `PAYMENTS_MOCK=false` (requires populating Stripe secret versions).

### Post-apply: Stripe secrets & database migrations

Populate the Stripe secrets in Secret Manager before running `environment = "production"`:

```bash
printf '%s' 'sk_live_...' | gcloud secrets versions add cloud-kitchen-production-stripe-secret-key --data-file=-
printf '%s' 'whsec_...'   | gcloud secrets versions add cloud-kitchen-production-stripe-webhook-secret --data-file=-
```

`startup.sh.tftpl` runs `flask --app wsgi db upgrade` automatically on VM boot; if needed you can also re-run it manually on the VM:

```bash
gcloud compute ssh "$(terraform output -raw compute_vm_name)" --zone="$(terraform output -raw compute_vm_zone)"
sudo docker exec ck-api flask --app wsgi db upgrade
```
