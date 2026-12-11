import json
import logging
import uuid
from datetime import datetime, timezone

from flask import current_app
from sqlalchemy import select

from ..extensions import db, get_redis
from ..models import OutboxEvent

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


EVENT_SCHEMA_VERSION = 1


def envelope(event_type: str, aggregate_type: str, aggregate_id, ordering_key: str, **data) -> dict:
    """Domain event envelope. `version` is the event schema version —
    consumers must tolerate unknown fields and missing optional ones."""
    return {
        "event_id": uuid.uuid4().hex,
        "type": event_type,
        "version": EVENT_SCHEMA_VERSION,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "aggregate_type": aggregate_type,
        "aggregate_id": str(aggregate_id),
        "ordering_key": ordering_key,
        "data": data,
    }


def emit(event_type: str, aggregate_type: str, aggregate_id, ordering_key: str, **data) -> OutboxEvent:
    """Write a domain event to the transactional outbox.

    MUST be called inside the same transaction as the state change —
    the relay publishes it asynchronously. This is the only way domain
    code should announce events (no direct bus.publish)."""
    env = envelope(event_type, aggregate_type, aggregate_id, ordering_key, **data)
    row = OutboxEvent(
        event_id=env["event_id"],
        event_type=event_type,
        event_version=EVENT_SCHEMA_VERSION,
        aggregate_type=aggregate_type,
        aggregate_id=str(aggregate_id),
        ordering_key=ordering_key,
        payload=env,
        occurred_at=datetime.fromisoformat(env["occurred_at"]),
    )
    db.session.add(row)
    return row


def unpublished_batch(limit: int = 100) -> list[OutboxEvent]:
    return list(db.session.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.published_at.is_(None))
        .order_by(OutboxEvent.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ))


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
