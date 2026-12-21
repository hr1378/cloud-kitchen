# Service 5: Secret Manager (runtime credentials fetched by Compute Engine SA)

resource "google_secret_manager_secret" "database_url" {
  secret_id = "${var.name_prefix}-${var.environment}-database-url"
  labels    = local.common_labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret_version" "database_url" {
  secret = google_secret_manager_secret.database_url.id
  secret_data = format(
    "postgresql+psycopg://%s:%s@%s:5432/%s",
    google_sql_user.app_user.name,
    random_password.db_password.result,
    google_sql_database_instance.postgres.private_ip_address,
    google_sql_database.app_db.name,
  )
}

resource "google_secret_manager_secret" "stripe_secret_key" {
  secret_id = "${var.name_prefix}-${var.environment}-stripe-secret-key"
  labels    = local.common_labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}

resource "google_secret_manager_secret" "stripe_webhook_secret" {
  secret_id = "${var.name_prefix}-${var.environment}-stripe-webhook-secret"
  labels    = local.common_labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.apis]
}
