variable "project_id" {
  description = "GCP project ID where Cloud Kitchen resources will be created."
  type        = string
}

variable "region" {
  description = "GCP region for Compute Engine, Cloud SQL, Memorystore, and networking."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment label (e.g., staging, production)."
  type        = string
  default     = "production"

  validation {
    condition     = contains(["dev", "staging", "production"], var.environment)
    error_message = "environment must be one of: dev, staging, production."
  }
}

variable "name_prefix" {
  description = "Prefix applied to all GCP resource names."
  type        = string
  default     = "cloud-kitchen"
}

# --- Compute Engine (up to 5 instances) ---

variable "machine_type" {
  description = "Compute Engine machine type for application/worker VMs."
  type        = string
  default     = "e2-medium"
}

variable "min_instances" {
  description = "Minimum number of Compute Engine instances in the Managed Instance Group."
  type        = number
  default     = 1

  validation {
    condition     = var.min_instances >= 1 && var.min_instances <= 5
    error_message = "min_instances must be between 1 and 5."
  }
}

variable "max_instances" {
  description = "Maximum number of Compute Engine instances in the Managed Instance Group (capped at 5)."
  type        = number
  default     = 5

  validation {
    condition     = var.max_instances >= 1 && var.max_instances <= 5
    error_message = "max_instances must be between 1 and 5."
  }
}

variable "app_port" {
  description = "HTTP port exposed by the application / reverse proxy on Compute Engine VMs."
  type        = number
  default     = 8000
}

variable "allowed_http_cidrs" {
  description = "Source CIDR blocks allowed to reach the Compute Engine HTTP/HTTPS endpoints."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "repo_url" {
  description = "Optional Git repository URL cloned on VM boot; leave empty to configure manually over IAP SSH."
  type        = string
  default     = ""
}

variable "repo_branch" {
  description = "Git branch checked out by the startup script when repo_url is set."
  type        = string
  default     = "master"
}

# --- Cloud Pub/Sub ---

variable "pubsub_topic_name" {
  description = "Pub/Sub topic name for domain outbox events (matches Config.PUBSUB_TOPIC)."
  type        = string
  default     = "order-events"
}

# --- Cloud SQL (PostgreSQL 16) ---

variable "db_tier" {
  description = "Cloud SQL machine tier."
  type        = string
  default     = "db-f1-micro"
}

variable "db_name" {
  description = "PostgreSQL database name."
  type        = string
  default     = "cloudkitchen"
}

variable "db_user" {
  description = "Application PostgreSQL user."
  type        = string
  default     = "ck_app"
}

variable "db_deletion_protection" {
  description = "Prevent accidental deletion of the Cloud SQL instance."
  type        = bool
  default     = true
}

# --- Memorystore (Redis 7) ---

variable "redis_tier" {
  description = "Memorystore for Redis tier (BASIC or STANDARD_HA)."
  type        = string
  default     = "BASIC"

  validation {
    condition     = contains(["BASIC", "STANDARD_HA"], var.redis_tier)
    error_message = "redis_tier must be BASIC or STANDARD_HA."
  }
}

variable "redis_memory_size_gb" {
  description = "Memorystore for Redis capacity in GB."
  type        = number
  default     = 1

  validation {
    condition     = var.redis_memory_size_gb >= 1 && var.redis_memory_size_gb <= 300
    error_message = "redis_memory_size_gb must be between 1 and 300."
  }
}

# --- App runtime configuration ---

variable "public_origin" {
  description = "Public HTTPS origin for CORS and Stripe redirect URLs."
  type        = string
  default     = "https://orders.example.com"
}
