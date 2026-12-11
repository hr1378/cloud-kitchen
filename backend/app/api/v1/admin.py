"""Admin/ops endpoints: dead-letter inspection & replay, consumer lag,
read-model stats. MVP: no auth — protect before production."""

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select

from ...extensions import db
from ...models import (
    ConsumerCursor, ConsumerFailure, DeadLetter, KitchenOrderStats, OutboxEvent,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _dlq_json(d: DeadLetter):
    return {
        "id": d.id,
        "consumer": d.consumer_name,
        "event_id": d.event_id,
        "event_type": d.event_type,
        "payload": d.payload,
        "error": d.error,
        "attempts": d.attempts,
        "failed_at": d.failed_at.isoformat() if d.failed_at else None,
        "replayed_at": d.replayed_at.isoformat() if d.replayed_at else None,
        "replay_count": d.replay_count,
    }


@bp.get("/events/dead-letters")
def list_dead_letters():
    q = select(DeadLetter).order_by(DeadLetter.id.desc())
    if request.args.get("pending") == "true":
        q = q.where(DeadLetter.replayed_at.is_(None))
    limit = min(int(request.args.get("limit", 50)), 200)
    rows = db.session.scalars(q.limit(limit))
    return jsonify({"dead_letters": [_dlq_json(d) for d in rows]})


@bp.post("/events/dead-letters/<int:dlq_id>/replay")
def replay_dead_letter(dlq_id: int):
    """Requeue a poison message: clears inbox dedup for that consumer+event
    and schedules a fresh retry cycle."""
    from ...models import InboxEvent
    from ...workers.consumer import MAX_ATTEMPTS

    dl = db.session.get(DeadLetter, dlq_id)
    if dl is None:
        return jsonify({"error": {"code": "NOT_FOUND", "message": "Dead letter not found"}}), 404

    # allow the consumer to process this event again
    db.session.execute(
        InboxEvent.__table__.delete().where(
            InboxEvent.consumer_name == dl.consumer_name,
            InboxEvent.event_id == dl.event_id,
        )
    )
    existing_failure = db.session.scalar(
        select(ConsumerFailure).where(
            ConsumerFailure.consumer_name == dl.consumer_name,
            ConsumerFailure.event_id == dl.event_id,
        )
    )
    if existing_failure:
        db.session.delete(existing_failure)
    db.session.add(ConsumerFailure(
        consumer_name=dl.consumer_name,
        event_id=dl.event_id,
        payload=dl.payload,
        attempts=1,
        last_error=f"replay of DLQ #{dl.id}: {dl.error}",
        next_retry_at=datetime.now(timezone.utc),
    ))
    dl.replayed_at = datetime.now(timezone.utc)
    dl.replay_count += 1
    db.session.commit()
    return jsonify({"ok": True, "replayed": _dlq_json(dl)})


@bp.get("/events/lag")
def consumer_lag():
    """Per-consumer lag: unpublished outbox count + cursor position."""
    unpublished = db.session.scalar(
        select(func.count(OutboxEvent.id)).where(OutboxEvent.published_at.is_(None))
    ) or 0
    max_outbox = db.session.scalar(select(func.max(OutboxEvent.id))) or 0
    cursors = db.session.scalars(select(ConsumerCursor)).all()
    return jsonify({
        "unpublished_outbox": unpublished,
        "max_outbox_id": max_outbox,
        "consumers": [
            {
                "name": c.consumer_name,
                "last_outbox_id": c.last_outbox_id,
                "lag": max_outbox - c.last_outbox_id,
            }
            for c in cursors
        ],
    })


@bp.get("/kitchens/<int:kitchen_id>/stats")
def kitchen_stats(kitchen_id: int):
    """CQRS read model — served from kitchen_order_stats projection."""
    row = db.session.get(KitchenOrderStats, kitchen_id)
    if row is None:
        return jsonify({
            "kitchen_id": kitchen_id, "total_orders": 0, "pending_count": 0,
            "active_count": 0, "delivered_count": 0, "cancelled_count": 0,
            "revenue_total": "0.00", "revenue_today": "0.00",
        })
    return jsonify({
        "kitchen_id": row.kitchen_id,
        "total_orders": row.total_orders,
        "pending_count": row.pending_count,
        "active_count": row.active_count,
        "delivered_count": row.delivered_count,
        "cancelled_count": row.cancelled_count,
        "revenue_total": str(row.revenue_total),
        "revenue_today": str(row.revenue_today),
        "last_event_at": row.last_event_at.isoformat() if row.last_event_at else None,
        "last_order_number": row.last_order_number,
    })
