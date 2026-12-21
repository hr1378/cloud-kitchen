# Cloud Kitchen — GCP Terraform

Provisions the core GCP infrastructure (5 GCP services) for running the Cloud Kitchen Platform on **Compute Engine** with **Cloud Pub/Sub** (`EVENT_BUS=gcp`):

1. **Compute Engine** (`compute.tf`, `network.tf`) — Custom VPC, private subnet, Cloud NAT, IAP SSH & health-check firewall rules, and a Regional Managed Instance Group + Autoscaler capped at **1–5 instances** (`min_instances` / `max_instances`).
2. **Cloud Pub/Sub** (`pubsub.tf`) — `order-events` topic (`PUBSUB_TOPIC`), ordered subscription `order-events-sub`, and dead-letter topic/subscription `order-events-dlq`.
3. **Cloud SQL for PostgreSQL 16** (`database.tf`) — Private-IP PostgreSQL 16 instance with automated backups + PITR, `cloudkitchen` database, and generated app credentials.
4. **Memorystore for Redis 7** (`redis.tf`) — Private-IP Redis 7 (`noeviction`) for carts, cache-aside, and rate limits.
5. **Secret Manager** (`secrets.tf`) — Stores `DATABASE_URL` and Stripe secret placeholders, accessed by the Compute Engine service account (`iam.tf`) with least-privilege IAM roles.

## Usage

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars
# Edit terraform.tfvars with your GCP project_id and public_origin

terraform init
terraform plan
terraform apply
```

### Post-apply: Stripe secrets & database migrations

Populate the Stripe secrets in Secret Manager so `PAYMENTS_MOCK=false` checkout works:

```bash
printf '%s' 'sk_live_...' | gcloud secrets versions add cloud-kitchen-production-stripe-secret-key --data-file=-
printf '%s' 'whsec_...'   | gcloud secrets versions add cloud-kitchen-production-stripe-webhook-secret --data-file=-
```

Then SSH to a VM via IAP (`gcloud compute ssh ... --tunnel-through-iap`) and run migrations once:

```bash
docker exec ck-api flask --app wsgi db upgrade
```
