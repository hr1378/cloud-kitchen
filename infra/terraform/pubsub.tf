# Service 2: Cloud Pub/Sub (matches backend/app/services/events.py EVENT_BUS=gcp)

resource "google_pubsub_topic" "order_events" {
  name   = var.pubsub_topic_name
  labels = local.common_labels

  message_retention_duration = "604800s" # 7 days

  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic" "order_events_dlq" {
  name   = "${var.pubsub_topic_name}-dlq"
  labels = local.common_labels

  message_retention_duration = "1209600s" # 14 days

  depends_on = [google_project_service.apis]
}

resource "google_pubsub_subscription" "order_events_sub" {
  name   = "${var.pubsub_topic_name}-sub"
  topic  = google_pubsub_topic.order_events.id
  labels = local.common_labels

  ack_deadline_seconds       = 30
  message_retention_duration = "604800s"
  retain_acked_messages      = false
  enable_message_ordering    = true

  retry_policy {
    minimum_backoff = "5s"
    maximum_backoff = "300s"
  }

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.order_events_dlq.id
    max_delivery_attempts = 5
  }

  expiration_policy {
    ttl = "" # never expire
  }
}

resource "google_pubsub_subscription" "order_events_dlq_sub" {
  name   = "${var.pubsub_topic_name}-dlq-sub"
  topic  = google_pubsub_topic.order_events_dlq.id
  labels = local.common_labels

  ack_deadline_seconds = 30
  expiration_policy {
    ttl = ""
  }
}
