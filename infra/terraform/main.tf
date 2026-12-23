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
    "secretmanager.googleapis.com",
    "servicenetworking.googleapis.com",
    "bigquery.googleapis.com",
  ])
}

resource "google_project_service" "apis" {
  for_each = local.required_apis

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# Use the existing GCP default network (no custom VPC, Cloud NAT, or firewall resources)
data "google_compute_network" "default" {
  name    = "default"
  project = var.project_id

  depends_on = [google_project_service.apis["compute.googleapis.com"]]
}
