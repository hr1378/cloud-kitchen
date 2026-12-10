import json
import logging

from flask import current_app

from ..extensions import get_redis

log = logging.getLogger(__name__)

# Redis channels / GCP topic are the transport; subscribers filter by order_id/kitchen_id.
ORDER_EVENTS_CHANNEL = "order-events"


class EventBus:
    """Publish order-domain events. Local dev uses Redis pub/sub;
    production uses Google Cloud Pub/Sub. Subscribers use SSE endpoints
    that listen on these channels (Redis) or poll (GCP bridge)."""

    def publish(self, event: dict) -> None:
        raise NotImplementedError

    def close(self) -> None:
        pass


class RedisEventBus(EventBus):
    def publish(self, event: dict) -> None:
        try:
            get_redis().publish(ORDER_EVENTS_CHANNEL, json.dumps(event))
        except Exception:
            # Event delivery must never fail the request; DB is the source of truth.
            log.exception("failed to publish event to redis")

    def close(self) -> None:
        pass


class GcpEventBus(EventBus):
    """Publishes to a GCP Pub/Sub topic. Requires google-cloud-pubsub and
    PUBSUB_EMULATOR_HOST for local testing."""

    def __init__(self):
        from google.cloud import pubsub_v1

        self._client = pubsub_v1.PublisherClient()
        project = current_app.config["PUBSUB_PROJECT"]
        self._topic_path = self._client.topic_path(project, current_app.config["PUBSUB_TOPIC"])

    def publish(self, event: dict) -> None:
        try:
            data = json.dumps(event).encode("utf-8")
            self._client.publish(self._topic_path, data).result(timeout=5)
        except Exception:
            log.exception("failed to publish event to pubsub")


_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _bus
    if _bus is None:
        kind = current_app.config["EVENT_BUS"]
        _bus = GcpEventBus() if kind == "gcp" else RedisEventBus()
    return _bus


def reset_event_bus() -> None:
    """Test helper."""
    global _bus
    _bus = None
