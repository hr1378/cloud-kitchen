output "compute_vm_name" {
  description = "Name of the single Compute Engine application VM."
  value       = google_compute_instance.app.name
}

output "compute_vm_zone" {
  description = "Zone containing the Compute Engine application VM."
  value       = google_compute_instance.app.zone
}

output "compute_vm_external_ip" {
  description = "Ephemeral external IP address of the application VM."
  value       = google_compute_instance.app.network_interface[0].access_config[0].nat_ip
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

output "bigquery_dataset_id" {
  description = "BigQuery dataset ID for Looker Studio reporting."
  value       = google_bigquery_dataset.analytics.dataset_id
}

output "bigquery_orders_table" {
  description = "Fully qualified BigQuery orders table ID."
  value       = "${var.project_id}.${google_bigquery_dataset.analytics.dataset_id}.${google_bigquery_table.orders.table_id}"
}

output "secret_ids" {
  description = "Secret Manager secret IDs for runtime configuration."
  value = {
    database_url          = google_secret_manager_secret.database_url.secret_id
    stripe_secret_key     = google_secret_manager_secret.stripe_secret_key.secret_id
    stripe_webhook_secret = google_secret_manager_secret.stripe_webhook_secret.secret_id
  }
}
