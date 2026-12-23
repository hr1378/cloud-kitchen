variable "project_id" {
  description = "GCP project ID where Cloud Kitchen resources will be created."
  type        = string
}

variable "region" {
  description = "GCP region for Compute Engine, Cloud SQL, and networking."
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "Compute Engine zone for the single application VM."
  type        = string
  default     = "us-central1-a"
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

# --- Compute Engine (single VM) ---

variable "machine_type" {
  description = "Compute Engine machine type for application/worker VMs."
  type        = string
  default     = "e2-medium"
}

variable "app_port" {
  description = "HTTP port exposed by the backend Docker container on Compute Engine VMs."
  type        = number
  default     = 8000
}

variable "repo_url" {
  description = "Git repository URL cloned on VM boot to build and run the app Docker containers."
  type        = string
  default     = "https://github.com/hr1378/cloud-kitchen.git"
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

variable "db_instance_name" {
  description = "Optional explicit Cloud SQL instance name (defaults to <name_prefix>-<environment>-pg-<random-hex> to avoid GCP's 1-week name reuse lock)."
  type        = string
  default     = ""
}

variable "db_deletion_protection" {
  description = "Prevent accidental deletion of the Cloud SQL instance."
  type        = bool
  default     = true
}

# --- BigQuery (Looker Studio reporting) ---

variable "bigquery_dataset_id" {
  description = "Single BigQuery dataset ID used for Looker Studio reporting."
  type        = string
  default     = "cloud_kitchen_analytics"
}

variable "bigquery_seed_sample_data" {
  description = "Load 10 sample rows into the BigQuery orders table so Looker Studio works immediately."
  type        = bool
  default     = true
}

# --- App runtime configuration ---

variable "public_origin" {
  description = "Public HTTPS origin for CORS and Stripe redirect URLs."
  type        = string
  default     = "https://orders.example.com"
}
