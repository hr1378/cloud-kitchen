locals {
  common_labels = {
    app         = "cloud-kitchen"
    environment = var.environment
    managed_by  = "terraform"
  }

  required_apis = toset([
    "compute.googleapis.com",
    "pubsub.googleapis.com",
    "sqladmin.googleapis.com",
    "redis.googleapis.com",
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
  ])
}

resource "google_project_service" "apis" {
  for_each = local.required_apis

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}
