"""Server-Sent Events for real-time order/kitchen updates.

Two wakeup paths:
1. Redis pub/sub listener thread (EVENT_BUS=redis) — low latency.
2. DB poll fallback every SSE_POLL_INTERVAL_SECONDS — always on, covers
   EVENT_BUS=gcp and any missed pub/sub messages. The DB (order.version /
   order_events) is the source of truth.
"""

import json
import logging
import queue
import threading
import time

from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ...extensions import db, get_redis
from ...models import Order
from ...services import rbac
from ...services.events import ORDER_EVENTS_CHANNEL
from .serializers import order_event_json, order_json

log = logging.getLogger(__name__)
bp = Blueprint("realtime", __name__, url_prefix="/stream")


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def _matches(ev: dict, order_id: int | None, kitchen_id: int | None) -> bool:
    # Envelope events nest fields under "data"; tolerate flat payloads too.
    data = ev.get("data") if isinstance(ev.get("data"), dict) else ev
    if order_id is not None and data.get("order_id") != order_id:
        return False
    if kitchen_id is not None and data.get("kitchen_id") != kitchen_id:
        return False
    return True


def _order_snapshot(order_id: int):
    order = db.session.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payment), selectinload(Order.kitchen))
        .where(Order.id == order_id)
    )
    if order is None:
        return None
    return order_json(order, include_payment=True)


def _redis_listener(out: queue.Queue, stop: threading.Event):
    """Forward pub/sub messages into `out` until stopped."""
    try:
        pubsub = get_redis().pubsub(ignore_subscribe_messages=True)
        pubsub.subscribe(ORDER_EVENTS_CHANNEL)
        while not stop.is_set():
            msg = pubsub.get_message(timeout=1.0)
            if msg and msg.get("type") == "message":
                try:
                    out.put(json.loads(msg["data"]))
                except (json.JSONDecodeError, KeyError):
                    continue
        pubsub.close()
    except Exception:
        log.exception("redis listener died; falling back to DB polling")


def _stream(order_id: int | None, kitchen_id: int | None):
    poll_interval = current_app.config["SSE_POLL_INTERVAL_SECONDS"]
    use_redis = current_app.config["EVENT_BUS"] == "redis"

    out: queue.Queue = queue.Queue()
    stop = threading.Event()
    listener = None
    if use_redis:
        listener = threading.Thread(target=_redis_listener, args=(out, stop), daemon=True)
        listener.start()

    last_version = None
    last_event_id = 0
    try:
        # Initial snapshot
        if order_id:
            snap = _order_snapshot(order_id)
            if snap:
                yield _sse({"type": "snapshot", "order": snap})
                last_version = snap["version"]
        else:
            yield _sse({"type": "ready", "kitchen_id": kitchen_id})

        while True:
            # Drain queued pub/sub events
            got_event = False
            while True:
                try:
                    ev = out.get_nowait()
                except queue.Empty:
                    break
                if _matches(ev, order_id, kitchen_id):
                    yield _sse({"type": "event", "event": ev})
                    got_event = True

            # DB poll: emit new order_events + snapshot on version change
            if order_id:
                from ...models import OrderEvent
                ev_row = db.session.scalar(
                    select(OrderEvent)
                    .where(OrderEvent.order_id == order_id, OrderEvent.id > last_event_id)
                    .order_by(OrderEvent.id)
                    .limit(1)
                )
                while ev_row is not None:
                    yield _sse({"type": "order_event", "event": order_event_json(ev_row)})
                    last_event_id = ev_row.id
                    ev_row = db.session.scalar(
                        select(OrderEvent)
                        .where(OrderEvent.order_id == order_id, OrderEvent.id > last_event_id)
                        .order_by(OrderEvent.id)
                        .limit(1)
                    )
                snap = _order_snapshot(order_id)
                if snap and snap["version"] != last_version:
                    last_version = snap["version"]
                    yield _sse({"type": "snapshot", "order": snap})
            elif kitchen_id:
                from ...services import order_service
                from ...models import TERMINAL_STATUSES
                active = order_service.list_kitchen_queue(kitchen_id)
                yield _sse({
                    "type": "queue",
                    "orders": [
                        {"id": o.id, "order_number": o.order_number, "status": o.status,
                         "version": o.version, "created_at": o.created_at.isoformat() if o.created_at else None,
                         "total": str(o.total), "items_count": sum(i.quantity for i in o.items)}
                        for o in active
                    ],
                })

            time.sleep(poll_interval)
            yield _sse({"type": "ping"})
    finally:
        stop.set()
        db.session.remove()


def _stream_forbidden():
    return jsonify({"error": {"code": "FORBIDDEN", "message": "Not authorized for this stream"}}), 403


@bp.get("/orders/<int:order_id>")
def order_stream(order_id):
    order = db.session.get(Order, order_id)
    if order is None:
        return jsonify({"error": {"code": "ORDER_NOT_FOUND", "message": "Order not found"}}), 404
    user = rbac.current_user()
    if user is not None:
        if not rbac.order_belongs_to_customer(order):
            return _stream_forbidden()
        if (user.role in rbac.KITCHEN_STAFF_ROLES
                and not rbac.user_manages_kitchen(user, order.kitchen_id)):
            return _stream_forbidden()
    else:
        # guests: EventSource can't send headers — match customer_ref param
        ref = request.args.get("customer_ref") or request.headers.get("X-Customer-Ref")
        if ref != order.customer_ref:
            return _stream_forbidden()
    return Response(
        stream_with_context(_stream(order_id=order_id, kitchen_id=None)),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@bp.get("/kitchens/<int:kitchen_id>")
def kitchen_stream(kitchen_id):
    user = rbac.current_user()
    if user is None or user.role == "customer":
        return _stream_forbidden()
    if user.role in rbac.KITCHEN_STAFF_ROLES:
        denied = rbac.require_kitchen_access(kitchen_id, roles=rbac.KITCHEN_STAFF_ROLES)
        if denied is not None:
            return denied
    return Response(
        stream_with_context(_stream(order_id=None, kitchen_id=kitchen_id)),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
