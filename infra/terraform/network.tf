# Service 1 (Network foundation for Compute Engine, Cloud SQL, and Memorystore)

resource "google_compute_network" "vpc" {
  name                    = "${var.name_prefix}-${var.environment}-vpc"
  auto_create_subnetworks = false

  depends_on = [google_project_service.apis]
}

resource "google_compute_subnetwork" "app" {
  name                     = "${var.name_prefix}-${var.environment}-subnet"
  ip_cidr_range            = "10.10.0.0/20"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  private_ip_google_access = true
}

# Private Services Access range for Cloud SQL & Memorystore private IPs
resource "google_compute_global_address" "private_services" {
  name          = "${var.name_prefix}-${var.environment}-psa"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.vpc.id
}

resource "google_service_networking_connection" "private_vpc_connection" {
  network                 = google_compute_network.vpc.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_services.name]

  depends_on = [google_project_service.apis]
}

# Cloud NAT allows Compute Engine VMs without external IPs to pull packages/images
resource "google_compute_router" "router" {
  name    = "${var.name_prefix}-${var.environment}-router"
  region  = var.region
  network = google_compute_network.vpc.id
}

resource "google_compute_router_nat" "nat" {
  name                               = "${var.name_prefix}-${var.environment}-nat"
  router                             = google_compute_router.router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}

# Firewall: allow HTTP/HTTPS/app port + GCP health checks + IAP SSH
resource "google_compute_firewall" "allow_app" {
  name    = "${var.name_prefix}-${var.environment}-allow-app"
  network = google_compute_network.vpc.name

  allow {
    protocol = "tcp"
    ports    = ["80", "443", tostring(var.app_port)]
  }

  source_ranges = var.allowed_http_cidrs
  target_tags   = ["ck-app"]
}

resource "google_compute_firewall" "allow_health_checks" {
  name    = "${var.name_prefix}-${var.environment}-allow-hc"
  network = google_compute_network.vpc.name

  allow {
    protocol = "tcp"
    ports    = ["80", tostring(var.app_port)]
  }

  source_ranges = ["35.191.0.0/16", "130.211.0.0/22"]
  target_tags   = ["ck-app"]
}

resource "google_compute_firewall" "allow_iap_ssh" {
  name    = "${var.name_prefix}-${var.environment}-allow-iap-ssh"
  network = google_compute_network.vpc.name

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }

  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["ck-app"]
}
