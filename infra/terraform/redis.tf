# Service 4: Memorystore for Redis 7 (carts, cache-aside, login rate limits)

resource "google_redis_instance" "cache" {
  name               = "${var.name_prefix}-${var.environment}-redis"
  region             = var.region
  tier               = var.redis_tier
  memory_size_gb     = var.redis_memory_size_gb
  redis_version      = "REDIS_7_0"
  authorized_network = google_compute_network.vpc.id
  connect_mode       = "PRIVATE_SERVICE_ACCESS"
  labels             = local.common_labels

  redis_configs = {
    maxmemory-policy = "noeviction"
  }

  depends_on = [google_service_networking_connection.private_vpc_connection]
}
