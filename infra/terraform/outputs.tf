output "vpc_network" {
  description = "VPC network self-link."
  value       = google_compute_network.vpc.id
}

output "compute_mig_name" {
  description = "Compute Engine Managed Instance Group name (scales 1..5 VMs)."
  value       = google_compute_region_instance_group_manager.app.name
}

output "compute_service_account" {
  description = "Service account attached to Compute Engine instances."
  value       = google_service_account.compute_sa.email
}

output "pubsub_topic" {
  description = "Cloud Pub/Sub topic for outbox events (PUBSUB_TOPIC)."
  value       = google_pubsub_topic.order_events.id
}

output "pubsub_subscription" {
  description = "Cloud Pub/Sub subscription for order-events."
  value       = google_pubsub_subscription.order_events_sub.id
}

output "pubsub_dlq_topic" {
  description = "Dead-letter Cloud Pub/Sub topic."
  value       = google_pubsub_topic.order_events_dlq.id
}

output "cloudsql_connection_name" {
  description = "Cloud SQL instance connection name."
  value       = google_sql_database_instance.postgres.connection_name
}

output "cloudsql_private_ip" {
  description = "Cloud SQL private IP address."
  value       = google_sql_database_instance.postgres.private_ip_address
}

output "redis_host" {
  description = "Memorystore Redis private host."
  value       = google_redis_instance.cache.host
}

output "redis_port" {
  description = "Memorystore Redis port."
  value       = google_redis_instance.cache.port
}

output "secret_ids" {
  description = "Secret Manager secret IDs for runtime configuration."
  value = {
    database_url          = google_secret_manager_secret.database_url.secret_id
    stripe_secret_key     = google_secret_manager_secret.stripe_secret_key.secret_id
    stripe_webhook_secret = google_secret_manager_secret.stripe_webhook_secret.secret_id
  }
}
