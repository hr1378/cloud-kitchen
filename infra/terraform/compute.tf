# Service 1: Compute Engine (Instance Template, Health Check, MIG capped at 5 instances)

resource "google_compute_region_instance_template" "app" {
  name_prefix  = "${var.name_prefix}-${var.environment}-"
  region       = var.region
  machine_type = var.machine_type
  tags         = ["ck-app"]
  labels       = local.common_labels

  disk {
    source_image = "debian-cloud/debian-12"
    auto_delete  = true
    boot         = true
    disk_size_gb = 30
    disk_type    = "pd-balanced"
  }

  network_interface {
    subnetwork = google_compute_subnetwork.app.id
    # No public IP attached by default; egress goes via Cloud NAT and admin SSH via IAP.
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
      redis_url         = "redis://${google_redis_instance.cache.host}:${google_redis_instance.cache.port}/0"
      db_secret_id      = google_secret_manager_secret.database_url.secret_id
      stripe_key_id     = google_secret_manager_secret.stripe_secret_key.secret_id
      stripe_webhook_id = google_secret_manager_secret.stripe_webhook_secret.secret_id
      public_origin     = var.public_origin
      repo_url          = var.repo_url
      repo_branch       = var.repo_branch
    })
  }

  lifecycle {
    create_before_destroy = true
  }

  depends_on = [
    google_project_service.apis,
    google_project_iam_member.compute_sa_bindings,
    google_secret_manager_secret_version.database_url,
  ]
}

resource "google_compute_health_check" "api_health" {
  name                = "${var.name_prefix}-${var.environment}-hc"
  check_interval_sec  = 15
  timeout_sec         = 5
  healthy_threshold   = 2
  unhealthy_threshold = 3

  http_health_check {
    port         = var.app_port
    request_path = "/healthz"
  }
}

resource "google_compute_region_instance_group_manager" "app" {
  name               = "${var.name_prefix}-${var.environment}-mig"
  region             = var.region
  base_instance_name = "${var.name_prefix}-vm"

  version {
    instance_template = google_compute_region_instance_template.app.self_link
  }

  named_port {
    name = "http"
    port = var.app_port
  }

  auto_healing_policies {
    health_check      = google_compute_health_check.api_health.id
    initial_delay_sec = 180
  }

  update_policy {
    type                         = "PROACTIVE"
    minimal_action               = "REPLACE"
    max_surge_fixed              = 3
    max_unavailable_fixed        = 0
    instance_redistribution_type = "PROACTIVE"
  }

  lifecycle {
    precondition {
      condition     = var.min_instances <= var.max_instances
      error_message = "min_instances must be less than or equal to max_instances."
    }
  }
}

resource "google_compute_region_autoscaler" "app" {
  name   = "${var.name_prefix}-${var.environment}-autoscaler"
  region = var.region
  target = google_compute_region_instance_group_manager.app.id

  autoscaling_policy {
    min_replicas    = var.min_instances
    max_replicas    = var.max_instances
    cooldown_period = 90

    cpu_utilization {
      target = 0.65
    }
  }
}
