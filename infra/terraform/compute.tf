# Service 1: a single Compute Engine VM running the application containers.

resource "google_compute_firewall" "allow_http" {
  name    = "${var.name_prefix}-${var.environment}-allow-http"
  network = data.google_compute_network.default.name

  allow {
    protocol = "tcp"
    ports    = ["80"]
  }

  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["http-server"]

  depends_on = [google_project_service.apis]
}

resource "google_compute_instance" "app" {
  name         = "${var.name_prefix}-${var.environment}-vm"
  zone         = var.zone
  machine_type = var.machine_type
  tags         = ["http-server"]
  labels       = local.common_labels

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-12"
      size  = 30
      type  = "pd-balanced"
    }
    auto_delete = true
  }

  network_interface {
    network = data.google_compute_network.default.id
    # Ephemeral public IP for outbound Docker/apt/git access without Cloud NAT.
    access_config {}
  }

  service_account {
    email  = google_service_account.compute_sa.email
    scopes = ["cloud-platform"]
  }

  metadata = {
    enable-oslogin = "TRUE"
    startup-script = templatefile("${path.module}/scripts/startup.sh.tftpl", {
      project_id        = var.project_id
      region            = var.region
      environment       = var.environment
      app_port          = var.app_port
      pubsub_topic      = google_pubsub_topic.order_events.name
      redis_url         = "redis://redis:6379/0"
      db_secret_id      = google_secret_manager_secret.database_url.secret_id
      stripe_key_id     = google_secret_manager_secret.stripe_secret_key.secret_id
      stripe_webhook_id = google_secret_manager_secret.stripe_webhook_secret.secret_id
      public_origin     = var.public_origin
      repo_url          = var.repo_url
      repo_branch       = var.repo_branch
    })
  }

  depends_on = [
    google_project_service.apis,
    google_project_iam_member.compute_sa_bindings,
    google_secret_manager_secret_version.database_url,
  ]
}
