# Least-privilege Service Account for Compute Engine instances

resource "google_service_account" "compute_sa" {
  account_id   = "${var.name_prefix}-gce-${var.environment}"
  display_name = "Cloud Kitchen Compute Engine SA (${var.environment})"
}

locals {
  compute_sa_roles = toset([
    "roles/pubsub.publisher",
    "roles/pubsub.subscriber",
    "roles/cloudsql.client",
    "roles/secretmanager.secretAccessor",
    "roles/logging.logWriter",
    "roles/monitoring.metricWriter",
  ])
}

resource "google_project_iam_member" "compute_sa_bindings" {
  for_each = local.compute_sa_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.compute_sa.email}"
}
